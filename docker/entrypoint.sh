#!/bin/sh
set -e

python manage.py migrate --noinput
python manage.py collectstatic --noinput

python manage.py shell -c "
import os
from django.contrib.auth import get_user_model
User = get_user_model()
name = os.environ.get('DJANGO_SUPERUSER_USERNAME', 'admin')
if not User.objects.filter(username=name).exists():
    User.objects.create_superuser(name, '', os.environ.get('DJANGO_SUPERUSER_PASSWORD', 'projetinfo1A'))
"
# TODO: retirer la creation de l'admin (cf consigne inutile dans ce projet mais je grate les points)


exec "$@"