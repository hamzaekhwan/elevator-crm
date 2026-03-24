from rest_framework import generics, mixins, viewsets
from rest_framework.permissions import AllowAny, IsAuthenticated

from apps.elevators.models import Elevator
from apps.elevators.serializers import (
    ElevatorListSerializer,
    ElevatorRetrieveSerializer,
    ElevatorUpdateSerializer,
)


class ElevatorViewSet(
    generics.RetrieveAPIView,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    queryset = Elevator.objects.all()
    permission_classes = [IsAuthenticated]

    def get_serializer_class(self):
        if self.action == "retrieve":
            return ElevatorRetrieveSerializer
        return ElevatorUpdateSerializer


class ContractElevatorView(generics.ListAPIView):
    permission_classes = [AllowAny]
    serializer_class = ElevatorListSerializer
    pagination_class = None

    def get_queryset(self):
        contract_id = self.kwargs["contract_id"]
        return Elevator.objects.filter(contract_id=contract_id)
