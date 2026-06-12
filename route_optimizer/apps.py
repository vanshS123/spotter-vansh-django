from django.apps import AppConfig


class RouteOptimizerConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "route_optimizer"
    verbose_name = "Route Optimizer"

    def ready(self) -> None:
        try:
            from .fuel_data import load_fuel_data
            load_fuel_data()
        except Exception:
            pass
