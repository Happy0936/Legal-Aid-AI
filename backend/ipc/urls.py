from django.urls import re_path
from . import views

# The frontend calls some endpoints with a trailing slash and some without,
# so every route accepts both ("/?").
routes = {
    'test': views.test_api,
    'getall': views.getAll,
    'search': views.search,
    'getQuestions': views.getQuestions,
    'addQuestion': views.addQuestion,
    'addAnswer': views.addAnswer,
    'register': views.register,
    'login': views.login,
    'vote': views.vote,
    'ai-chat': views.ai_chat_assistant,
    'chat': views.ai_chat_assistant,
    'getUserQuestions': views.getUserQuestions,
    'deleteQuestion': views.deleteQuestion,
    'getUserAnswers': views.getUserAnswers,
    'deleteAnswer': views.deleteAnswer,
    'semantic-search': views.semantic_search_api,
    'diagnostics': views.system_diagnostics,
}

urlpatterns = [re_path(rf'^{name}/?$', view, name=name) for name, view in routes.items()] + [
    re_path(r'^question/(?P<question_id>\d+)/?$', views.getQuestionDetails, name='question_details'),
]
