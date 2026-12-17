from django.urls import path
from src import public_results
from website import views

urlpatterns = [
    path('', views.home, name='home'),
    # path('login', views.loginPage, name='login'),
    # path('logout', views.logoutUser, name='logout'),
    path('about', views.about, name='about'),

    path('gallery', views.gallery, name='gallery'),
    path('gallery/<pk>', views.single_gallery, name='single-gallery'),
    path('staff-single/<pk>', views.staff_single, name='staff-single'),
    path('news', views.news, name="news"),
    path('news/<pk>', views.news_single, name='news-single'),
    path('contact', views.contact, name="website-contact"),
    path('journals', views.journals, name="journals"),
    # Parent result checker (session + term + type + reg no; no login/token).
    path('check-result', public_results.check_result, name="check-result"),
    path('check-result/', public_results.check_result),
    path('check-result/view', public_results.view_result, name='check-result-view'),
    path('check-result/pdf', public_results.download_result_pdf, name='check-result-pdf'),
    # Short shareable link for the parent Android app (newsletters, WhatsApp).
    path('downloadwallet', views.download_app, name='download-app'),
    path('downloadwallet/', views.download_app),
    # Earlier name, kept so any link already shared keeps working.
    path('downloadapk', views.download_app),
    path('downloadapk/', views.download_app),
]
