"""Secret redaction and restricted shell environment helpers."""

import os
from pathlib import Path

SENSITIVE_ENV_NAME_MARKERS = ("API_KEY", "TOKEN", "SECRET", "PASSWORD")
REDACTED_VALUE = "<redacted>"


class RuntimeSecretsMixin:
    @staticmethod
    def looks_sensitive_env_name(name):
        upper = str(name).upper()
        return any(
            upper == marker
            or upper.endswith(marker)
            or upper.endswith(f"_{marker}")
            for marker in SENSITIVE_ENV_NAME_MARKERS
        )

    def is_secret_env_name(self, name):
        upper = str(name).upper()
        return upper in self.secret_env_names or self.looks_sensitive_env_name(upper)

    def configured_secret_env_items(self):
        items = [
            (name, value)
            for name, value in os.environ.items()
            if str(name).upper() in self.secret_env_names and value
        ]
        return sorted(items, key=lambda item: item[0])

    def detected_secret_env_items(self):
        items = [
            (name, value)
            for name, value in os.environ.items()
            if self.is_secret_env_name(name) and value
        ]
        return sorted(items, key=lambda item: item[0])

    def secret_env_summary(self):
        names = [name for name, _ in self.configured_secret_env_items()]
        return {"secret_env_count": len(names), "secret_env_names": names}

    def detected_secret_env_summary(self):
        names = [name for name, _ in self.detected_secret_env_items()]
        return {"secret_env_count": len(names), "secret_env_names": names}

    def redact_text(self, text):
        text = str(text)
        for _, value in sorted(
            self.detected_secret_env_items(), key=lambda item: len(item[1]), reverse=True
        ):
            text = text.replace(value, REDACTED_VALUE)
        return text

    def redact_artifact(self, value, key=None):
        if key and self.is_secret_env_name(key):
            return REDACTED_VALUE
        if isinstance(value, dict):
            return {
                str(item_key): self.redact_artifact(item_value, key=item_key)
                for item_key, item_value in value.items()
            }
        if isinstance(value, (list, tuple)):
            return [self.redact_artifact(item, key=key) for item in value]
        if isinstance(value, str):
            return self.redact_text(value)
        return value

    def shell_env(self):
        env = {
            name: os.environ[name]
            for name in self.shell_env_allowlist
            if name in os.environ
        }
        if os.name == "nt":
            system_root = (
                os.environ.get("SystemRoot")
                or os.environ.get("SYSTEMROOT")
                or r"C:\Windows"
            )
            comspec = (
                os.environ.get("ComSpec")
                or os.environ.get("COMSPEC")
                or str(Path(system_root) / "System32" / "cmd.exe")
            )
            env.setdefault("SystemRoot", system_root)
            env.setdefault("SYSTEMROOT", system_root)
            env.setdefault("ComSpec", comspec)
            env.setdefault("COMSPEC", comspec)
        env["PWD"] = str(self.root)
        if "PATH" not in env and os.environ.get("PATH"):
            env["PATH"] = os.environ["PATH"]
        return env
