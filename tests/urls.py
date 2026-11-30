"""URLConf for template-tag tests that hit ``/`` via the test client."""

from django.http import HttpResponse
from django.template import RequestContext, Template
from django.urls import path


def home(request):
    template = Template("{% load blueskyfeed_tags %}{% bluesky_feed %}")
    return HttpResponse(template.render(RequestContext(request)))


urlpatterns = [
    path("", home),
]
