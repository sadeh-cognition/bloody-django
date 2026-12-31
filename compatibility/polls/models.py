from django.db import models


class Question(models.Model):
    question_text = models.TextField()
    pub_date = models.IntegerField()
    description = models.TextField(default="")


class Choice(models.Model):
    question = models.ForeignKey(Question, on_delete=models.CASCADE)
    choice_text = models.TextField()
    votes = models.IntegerField(default=0)
