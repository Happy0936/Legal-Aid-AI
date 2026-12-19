import os
import logging

from django.contrib.auth import authenticate
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator, EmptyPage, PageNotAnInteger
from django.db import connection, transaction
from django.db.models import Min, Q
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import IPCSections, CommunityQuestions, CommunityAnswers, QuestionLike, AnswerLike
from .serializers import IPCSerializer, CommunityQuestionSerializer, CommunityAnswerSerializer

logger = logging.getLogger(__name__)

ANONYMOUS = "Anonymous User"


# ==========================================
# Helpers
# ==========================================

def _int(value, default):
    try:
        return max(1, int(value))
    except (TypeError, ValueError):
        return default


def _paginate(queryset, request, default_per_page):
    page = _int(request.data.get('page'), 1)
    per_page = min(_int(request.data.get('per_page'), default_per_page), 50)
    paginator = Paginator(queryset, per_page)
    try:
        items = paginator.page(page)
    except (EmptyPage, PageNotAnInteger):
        items = []
    return items, paginator, page


def _ipc_queryset():
    # The table may contain duplicate rows for the same section; keep one per section.
    first_ids = (
        IPCSections.objects.values('section_number')
        .order_by()
        .annotate(first_id=Min('id'))
        .values_list('first_id', flat=True)
    )
    return IPCSections.objects.filter(id__in=list(first_ids)).order_by('id')


# ==========================================
# IPC sections
# ==========================================

@api_view(['GET', 'POST'])
def getAll(request):
    ipcs = _ipc_queryset()
    return Response(IPCSerializer(ipcs, many=True).data)


@api_view(['POST'])
def search(request):
    query = (request.data.get('search') or '').strip()
    if len(query) < 2:
        return Response({"aisearch": "", "ipcs": [], "questions": [], "answers": []})

    ipcs = _ipc_queryset().filter(
        Q(description__icontains=query) | Q(offense__icontains=query) | Q(section_number__icontains=query)
    )[:20]
    questions = CommunityQuestions.objects.filter(
        Q(title__icontains=query) | Q(content__icontains=query)
    ).order_by('-created_at')[:20]
    answers = CommunityAnswers.objects.filter(content__icontains=query).order_by('-created_at')[:20]
    ctx = {'request': request}

    return Response({
        "aisearch": aisearch(query),
        "ipcs": IPCSerializer(ipcs, many=True).data,
        "questions": CommunityQuestionSerializer(questions, many=True, context=ctx).data,
        "answers": CommunityAnswerSerializer(answers, many=True, context=ctx).data,
    })


# ---- Lightweight keyword (TF-IDF) best match, used for the "perfect match" box in Search ----

_tfidf = None


def _load_tfidf():
    global _tfidf
    if _tfidf is None:
        try:
            import pandas as pd
            from sklearn.feature_extraction.text import TfidfVectorizer

            csv_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ipc_sections.csv")
            data = pd.read_csv(csv_path).fillna("")
            text = data["Description"] + " " + data["Offense"]
            vectorizer = TfidfVectorizer(stop_words='english')
            _tfidf = (data, vectorizer, vectorizer.fit_transform(text))
        except Exception as e:
            logger.error(f"TF-IDF search unavailable: {e}")
            _tfidf = False
    return _tfidf


def aisearch(query):
    loaded = _load_tfidf()
    if not loaded:
        return ""
    from sklearn.metrics.pairwise import cosine_similarity

    data, vectorizer, vectors = loaded
    sims = cosine_similarity(vectorizer.transform([query]), vectors)[0]
    best = sims.argmax()
    if sims[best] <= 0:
        return ""
    return data.iloc[best]['Description']


# ==========================================
# Community questions & answers
# ==========================================

@api_view(['POST'])
def getQuestions(request):
    questions = CommunityQuestions.objects.all().order_by('-created_at')
    items, paginator, page = _paginate(questions, request, 9)
    return Response({
        'questions': CommunityQuestionSerializer(items, many=True, context={'request': request}).data,
        'total_pages': paginator.num_pages,
        'total_count': paginator.count,
        'current_page': page,
    })


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def addQuestion(request):
    title = (request.data.get('title') or '').strip()
    content = (request.data.get('content') or '').strip()
    if not title or not content:
        return Response({"error": "Title and content are required"}, status=400)
    if len(title) > 255:
        return Response({"error": "Title must be 255 characters or fewer"}, status=400)

    question = CommunityQuestions.objects.create(title=title, content=content, user_id=request.user.email)
    return Response({
        "message": "Question added successfully",
        "question": CommunityQuestionSerializer(question, context={'request': request}).data,
    }, status=201)


@api_view(['GET', 'POST'])
def getQuestionDetails(request, question_id):
    try:
        question = CommunityQuestions.objects.get(id=question_id)
    except CommunityQuestions.DoesNotExist:
        return Response({"error": "Question not found"}, status=404)

    answers = CommunityAnswers.objects.filter(question=question).order_by('created_at')
    ctx = {'request': request}
    return Response({
        "question": CommunityQuestionSerializer(question, context=ctx).data,
        "answers": CommunityAnswerSerializer(answers, many=True, context=ctx).data,
    })


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def addAnswer(request):
    content = (request.data.get('content') or '').strip()
    if not content:
        return Response({"error": "Answer content is required"}, status=400)
    try:
        question = CommunityQuestions.objects.get(id=request.data.get('question_id'))
    except (CommunityQuestions.DoesNotExist, ValueError, TypeError):
        return Response({"error": "Question not found"}, status=404)

    # The author always comes from the logged-in user, never from the request body
    answer = CommunityAnswers.objects.create(question=question, content=content, user_id=request.user.email)
    return Response(CommunityAnswerSerializer(answer, context={'request': request}).data, status=201)


def _apply_vote(item, like_model, like_filter, user, vote_type):
    """Toggle a like (1) or dislike (0). Voting the same way twice removes the vote."""
    with transaction.atomic():
        like = like_model.objects.select_for_update().filter(user=user, **like_filter).first()
        if like and like.vote_type == vote_type:
            like.delete()
            current = -1
        elif like:
            like.vote_type = vote_type
            like.save()
            current = vote_type
        else:
            like_model.objects.create(user=user, vote_type=vote_type, **like_filter)
            current = vote_type

        # Recount from the vote table so the totals can never drift
        votes = like_model.objects.filter(**like_filter)
        item.likes = votes.filter(vote_type=1).count()
        item.dislikes = votes.filter(vote_type=0).count()
        item.save(update_fields=['likes', 'dislikes'])
    return current


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def vote(request):
    item_type = request.data.get('item_type')
    item_id = request.data.get('item_id')
    try:
        vote_type = int(request.data.get('vote_type'))
    except (TypeError, ValueError):
        vote_type = None

    if item_type not in ('question', 'answer') or vote_type not in (0, 1):
        return Response({"error": "Invalid item type or vote type"}, status=400)

    try:
        if item_type == 'question':
            item = CommunityQuestions.objects.get(id=item_id)
            current = _apply_vote(item, QuestionLike, {'question': item}, request.user, vote_type)
        else:
            item = CommunityAnswers.objects.get(id=item_id)
            current = _apply_vote(item, AnswerLike, {'answer': item}, request.user, vote_type)
    except (CommunityQuestions.DoesNotExist, CommunityAnswers.DoesNotExist, ValueError, TypeError):
        return Response({"error": f"{item_type.capitalize()} not found"}, status=404)

    return Response({
        "message": "Vote recorded successfully",
        "likes": item.likes,
        "dislikes": item.dislikes,
        "vote": current,
    })


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def getUserQuestions(request):
    questions = CommunityQuestions.objects.filter(user_id=request.user.email).order_by('-created_at')
    items, paginator, page = _paginate(questions, request, 5)
    return Response({
        'questions': CommunityQuestionSerializer(items, many=True, context={'request': request}).data,
        'total_pages': paginator.num_pages,
        'total_count': paginator.count,
        'current_page': page,
    })


@api_view(['POST', 'DELETE'])
@permission_classes([IsAuthenticated])
def deleteQuestion(request):
    deleted, _ = CommunityQuestions.objects.filter(
        id=request.data.get('question_id'), user_id=request.user.email
    ).delete()
    if not deleted:
        return Response({"error": "Question not found or unauthorized"}, status=404)
    return Response({"message": "Question deleted successfully"})


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def getUserAnswers(request):
    answers = CommunityAnswers.objects.filter(user_id=request.user.email).order_by('-created_at')
    items, paginator, page = _paginate(answers, request, 5)
    return Response({
        'answers': CommunityAnswerSerializer(items, many=True, context={'request': request}).data,
        'total_pages': paginator.num_pages,
        'total_count': paginator.count,
        'current_page': page,
    })


@api_view(['POST', 'DELETE'])
@permission_classes([IsAuthenticated])
def deleteAnswer(request):
    deleted, _ = CommunityAnswers.objects.filter(
        id=request.data.get('answer_id'), user_id=request.user.email
    ).delete()
    if not deleted:
        return Response({"error": "Answer not found or unauthorized"}, status=404)
    return Response({"message": "Answer deleted successfully"})


# ==========================================
# Accounts
# ==========================================

@api_view(['POST'])
def register(request):
    username = (request.data.get('username') or '').strip()
    email = (request.data.get('email') or '').strip().lower()
    password = request.data.get('password') or ''

    if not username or not email or not password:
        return Response({"error": "All fields are required"}, status=400)
    if '@' not in email:
        return Response({"error": "Please enter a valid email address"}, status=400)
    if User.objects.filter(username__iexact=username).exists():
        return Response({"error": "Username already exists"}, status=400)
    if User.objects.filter(email__iexact=email).exists():
        return Response({"error": "An account with this email already exists"}, status=400)
    try:
        validate_password(password, User(username=username, email=email))
    except ValidationError as e:
        return Response({"error": " ".join(e.messages)}, status=400)

    user = User.objects.create_user(username=username, email=email, password=password)
    token, _ = Token.objects.get_or_create(user=user)
    return Response({"message": "User registered successfully", "token": token.key}, status=201)


@api_view(['POST'])
def login(request):
    email = (request.data.get('email') or '').strip()
    password = request.data.get('password') or ''
    if not email or not password:
        return Response({"error": "Email and password are required"}, status=400)

    user = User.objects.filter(email__iexact=email).first()
    if user is None:
        return Response({"error": "User not found. Please check your email and try again."}, status=404)

    user = authenticate(username=user.username, password=password)
    if not user:
        return Response({"error": "Invalid credentials. Please check your email and password and try again."}, status=400)

    token, _ = Token.objects.get_or_create(user=user)
    return Response({"message": "Login successful", "token": token.key, "email": user.email})


# ==========================================
# AI & RAG
# ==========================================

def _rag():
    # Imported lazily so the rest of the API works even if AI packages fail to load
    import rag_service
    return rag_service


@api_view(['GET'])
def test_api(request):
    return Response({"message": "Test API successful"}, status=status.HTTP_200_OK)


# ==========================================
# 2. NEW AI & RAG VIEWS
# ==========================================

@api_view(['POST'])
def semantic_search_api(request):
    user_query = request.data.get('query', '')
    if not user_query:
        logger.warning("[Semantic Search] Missing query parameter")
        return Response({'error': 'Query parameter is required'}, status=status.HTTP_400_BAD_REQUEST)
    
    try:
        results = _rag().perform_rag_search(user_query)
        return Response(results, status=status.HTTP_200_OK)
    except Exception as e:
        logger.exception("[Semantic Search] Execution failed")
        return Response({'error': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

@api_view(['POST'])
def ai_chat_assistant(request):
    """
    Handles conversational history payload from the frontend.
    """
    chat_history = request.data.get('chat_history') or request.data.get('messages') or []
    if not isinstance(chat_history, list):
        return Response({'error': 'chat_history must be a list'}, status=status.HTTP_400_BAD_REQUEST)
    
    if not chat_history:
        # Fallback in case frontend sends 'message' instead of 'chat_history'
        single_msg = request.data.get('message')
        if single_msg:
            chat_history = [{"role": "user", "content": single_msg}]
        else:
            logger.warning("[AI Chat] Missing chat_history parameter")
            return Response({'error': 'chat_history is required'}, status=status.HTTP_400_BAD_REQUEST)
    
    try:
        response_text = _rag().perform_conversational_chat(chat_history)
        return Response({"response": response_text}, status=status.HTTP_200_OK)
    except Exception as e:
        logger.exception("[AI Chat] Execution failed")
        return Response({'error': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

@api_view(['GET'])
def system_diagnostics(request):
    """
    Diagnostic endpoint to verify connections without triggering an LLM call.
    """
    health = {
        "database": "unknown",
        "faiss_index_exists": os.path.exists(os.path.join(os.path.dirname(__file__), '..', 'faiss_ipc_index', 'index.faiss')),
        "api_key_set": bool(os.getenv("GROQ_API_KEY")),
    }
    
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
        health["database"] = "healthy"
    except Exception as e:
        health["database"] = f"error: {str(e)}"

    return Response(health)