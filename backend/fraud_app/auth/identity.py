"""What the app needs from a sign-in service. Local accounts or Cognito."""

from dataclasses import dataclass
from typing import Protocol


class UsernameTaken(Exception):
    pass


class WrongCredentials(Exception):
    pass


class NotConfirmed(Exception):
    """The password was right, but the emailed code was never entered."""


class WrongCode(Exception):
    pass


class PasswordRefused(Exception):
    """The sign-in service does not accept this new password."""


@dataclass(frozen=True)
class Identity:
    sub: str  # permanent ID
    username: str


class SignInService(Protocol):
    def is_taken(self, username: str) -> bool: ...

    def sign_up(self, username: str, email: str, password: str) -> None: ...

    def confirm(self, username: str, code: str) -> None: ...

    def sign_in(self, username: str, password: str) -> Identity: ...

    def send_reset_code(self, username: str) -> None:
        """Says nothing when the account does not exist."""

    def reset_password(self, username: str, code: str, password: str) -> Identity: ...
