from rest_framework import serializers
from .models import IPCSections, CommunityQuestions, CommunityAnswers, QuestionLike, AnswerLike

ANONYMOUS = "Anonymous User"


class IPCSerializer(serializers.ModelSerializer):
    class Meta:
        model = IPCSections
        fields = '__all__'


class _VoteMixin:
    like_model = None
    like_field = None

    def get_vote(self, obj):
        request = self.context.get('request')
        if request and request.user and request.user.is_authenticated:
            like = self.like_model.objects.filter(user=request.user, **{self.like_field: obj}).first()
            return like.vote_type if like else -1
        return -1

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if not data.get('user_id'):
            data['user_id'] = ANONYMOUS
        return data


class CommunityQuestionSerializer(_VoteMixin, serializers.ModelSerializer):
    like_model = QuestionLike
    like_field = 'question'
    vote = serializers.SerializerMethodField()
    answer_count = serializers.SerializerMethodField()

    class Meta:
        model = CommunityQuestions
        fields = '__all__'
        read_only_fields = ['likes', 'dislikes', 'created_at', 'user_id']

    def get_answer_count(self, obj):
        return obj.communityanswers_set.count()


class CommunityAnswerSerializer(_VoteMixin, serializers.ModelSerializer):
    like_model = AnswerLike
    like_field = 'answer'
    vote = serializers.SerializerMethodField()

    class Meta:
        model = CommunityAnswers
        fields = '__all__'
        read_only_fields = ['likes', 'dislikes', 'created_at', 'user_id']

    def to_representation(self, instance):
        data = super().to_representation(instance)
        # The frontend shows "Re: <question title>" and links to the question
        data['question'] = {'id': instance.question_id, 'title': instance.question.title}
        return data
