from rest_framework import serializers
from rest_framework.permissions import AllowAny

from apps.elevators.models import Elevator


class ElevatorSpecSerializer(serializers.Serializer):
    elevator_type = serializers.CharField(allow_null=True)
    capacity_kg = serializers.CharField(allow_null=True)
    capacity_persons = serializers.CharField(allow_null=True)
    speed_ms = serializers.FloatField(allow_null=True)
    stops_number = serializers.CharField(allow_null=True)
    hole_depth = serializers.CharField(allow_null=True)
    doors_type = serializers.CharField(allow_null=True)
    well_dimensions = serializers.CharField(allow_null=True)
    entrances_number = serializers.CharField(allow_null=True)
    room_dimensions = serializers.CharField(allow_null=True)
    room_finishing = serializers.CharField(allow_null=True)
    outdoor_dimensions = serializers.CharField(allow_null=True)
    engine = serializers.CharField(allow_null=True)
    engine_location = serializers.CharField(allow_null=True)
    control_panel = serializers.CharField(allow_null=True)
    battery = serializers.CharField(allow_null=True)
    battery_job = serializers.CharField(allow_null=True)


class ElevatorSerializer(serializers.ModelSerializer):
    """Serializer لعرض المصعد"""

    class Meta:
        model = Elevator
        fields = [
            "id",
            "elevator_no",
            "note",
            "contract",
            "elevator_spec",
            "room_spec",
            "created_at",
        ]
        read_only_fields = ["id", "elevator_no", "created_at"]


class RoomSpecSerializer(serializers.Serializer):
    interior_walls = serializers.CharField(allow_null=True)
    external_walls = serializers.CharField(allow_null=True)
    roof = serializers.CharField(allow_null=True)
    handle = serializers.CharField(allow_null=True)
    lighting = serializers.CharField(allow_null=True)
    fan = serializers.CharField(allow_null=True)
    ligth_curtain = serializers.CharField(allow_null=True)
    intercom = serializers.CharField(allow_null=True)
    buttons_panel = serializers.CharField(allow_null=True)
    buttons_screen = serializers.CharField(allow_null=True)
    alarm = serializers.CharField(allow_null=True)
    mirror = serializers.CharField(allow_null=True)
    floor = serializers.CharField(allow_null=True)
    door = serializers.CharField(allow_null=True)


class ElevatorListSerializer(serializers.ModelSerializer):
    permission_classes = [AllowAny]
    elevator_spec = ElevatorSpecSerializer()
    room_spec = RoomSpecSerializer()

    class Meta:
        model = Elevator
        fields = ["id", "note", "elevator_no", "elevator_spec", "room_spec"]


class ElevatorRetrieveSerializer(ElevatorListSerializer):
    pass


class ElevatorUpdateSerializer(serializers.ModelSerializer):
    elevator_spec = ElevatorSpecSerializer()
    room_spec = RoomSpecSerializer()

    class Meta:
        model = Elevator
        fields = ["note", "elevator_spec", "room_spec"]
