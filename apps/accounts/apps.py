from django.apps import AppConfig
from django.db.models.signals import post_migrate


class AccountsConfig(AppConfig):
    name = "apps.accounts"

    def ready(self):
        from .roles import sync_roles

        post_migrate.connect(
            lambda sender, using="default", **kw: sender.name == self.name and sync_roles(using),
            weak=False,
            dispatch_uid="accounts.sync_roles",
        )
