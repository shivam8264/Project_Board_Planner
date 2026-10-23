from django.urls import path

from . import views

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("api", views.api_index),
    path("api/rpc/<str:method>", views.rpc),
    # users
    path("api/users", views.users),
    path("api/users/<str:user_id>", views.user_detail),
    path("api/users/<str:user_id>/teams", views.user_teams),
    # teams
    path("api/teams", views.teams),
    path("api/teams/<str:team_id>", views.team_detail),
    path("api/teams/<str:team_id>/users", views.team_users),
    path("api/teams/<str:team_id>/boards", views.team_boards),
    # boards & tasks
    path("api/boards", views.boards),
    path("api/boards/<str:board_id>", views.board_detail),
    path("api/boards/<str:board_id>/close", views.board_close),
    path("api/boards/<str:board_id>/export", views.board_export),
    path("api/boards/<str:board_id>/tasks", views.board_tasks),
    path("api/tasks/<str:task_id>", views.task_detail),
    # exported reports
    path("exports/<str:file_name>", views.export_file),
]
