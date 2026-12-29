"""REST API at /api/v1/ for a future mobile app. One endpoint for every module."""
from django.core.exceptions import ValidationError as ModelError
from rest_framework import serializers, viewsets
from rest_framework.routers import DefaultRouter

from .models import Owned
from .registry import MODULES

PRIVATE = {"journal"}  # stays behind the journal lock, so it is not in the API


def serializer_for(module):
    meta = type("Meta", (), {"model": module.model, "fields": ["id", *module.fields],
                             "ref_name": module.key})

    def __init__(self, *args, **kwargs):
        serializers.ModelSerializer.__init__(self, *args, **kwargs)
        user = self.context["request"].user
        for item in self.fields.values():
            choice = getattr(item, "child_relation", item)
            if isinstance(choice, serializers.PrimaryKeyRelatedField) \
                    and issubclass(choice.queryset.model, Owned):
                choice.queryset = choice.queryset.model.objects.mine(user)

    def validate(self, data):
        obj = self.instance or module.model()
        obj.user = self.context["request"].user
        many = {f.name for f in module.model._meta.many_to_many}
        for name, value in data.items():
            if name not in many:
                setattr(obj, name, value)
        try:
            obj.clean()
            obj.validate_constraints()
        except ModelError as error:
            raise serializers.ValidationError(serializers.as_serializer_error(error))
        return data

    return type(f"{module.model.__name__}Serializer", (serializers.ModelSerializer,),
                {"Meta": meta, "__init__": __init__, "validate": validate})


def viewset_for(module):
    class OwnedViewSet(viewsets.ModelViewSet):
        serializer_class = serializer_for(module)

        def get_queryset(self):
            return module.model.objects.mine(self.request.user).order_by("-pk")

        def perform_create(self, serializer):
            serializer.save(user=self.request.user)

        def perform_destroy(self, instance):
            instance.soft_delete()

    OwnedViewSet.__name__ = f"{module.model.__name__}ViewSet"
    return OwnedViewSet


router = DefaultRouter()
for _module in MODULES:
    if _module.key not in PRIVATE:
        router.register(_module.key, viewset_for(_module), basename=f"api-{_module.key}")
