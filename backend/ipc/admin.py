from django.contrib import admin

from .models import IPCSections, CommunityQuestions, CommunityAnswers, QuestionLike, AnswerLike


@admin.register(IPCSections)
class IPCSectionsAdmin(admin.ModelAdmin):
    list_display = ('section_number', 'offense', 'punishment')
    search_fields = ('section_number', 'offense', 'description')


@admin.register(CommunityQuestions)
class CommunityQuestionsAdmin(admin.ModelAdmin):
    list_display = ('title', 'user_id', 'likes', 'dislikes', 'created_at')
    search_fields = ('title', 'content', 'user_id')


@admin.register(CommunityAnswers)
class CommunityAnswersAdmin(admin.ModelAdmin):
    list_display = ('question', 'user_id', 'likes', 'dislikes', 'created_at')
    search_fields = ('content', 'user_id')


admin.site.register(QuestionLike)
admin.site.register(AnswerLike)
