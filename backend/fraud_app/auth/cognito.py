"""Sign-in on AWS. Cognito keeps the passwords and sends the emailed codes."""

import base64
import hmac
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from fraud_app.auth.identity import (
    Identity,
    NotConfirmed,
    PasswordRefused,
    UsernameTaken,
    WrongCode,
    WrongCredentials,
)
from fraud_app.auth.sessions import TooMany

WAIT_SECONDS = 60


@contextmanager
def _errors(**meanings: type[Exception]) -> Iterator[None]:
    """Turn the named Cognito errors into ours. Any other error is a real failure."""
    try:
        yield
    except ClientError as error:
        code = error.response["Error"]["Code"]
        if code in ("TooManyRequestsException", "LimitExceededException"):
            raise TooMany(WAIT_SECONDS) from error
        if code in meanings:
            raise meanings[code] from error
        raise


class CognitoSignIn:
    def __init__(self, region: str, pool_id: str, client_id: str, client_secret: str) -> None:
        self.pool_id, self.client_id, self._secret = pool_id, client_id, client_secret
        settings = Config(connect_timeout=3, read_timeout=10, retries={"total_max_attempts": 2})
        self.cognito: Any = boto3.client("cognito-idp", region_name=region, config=settings)

    def _app(self, username: str) -> dict[str, str]:
        """Proves the call comes from our server, because only it knows the client secret."""
        proof = hmac.digest(self._secret.encode(), (username + self.client_id).encode(), "sha256")
        return {
            "ClientId": self.client_id,
            "Username": username,
            "SecretHash": base64.b64encode(proof).decode(),
        }

    def _find(self, username: str) -> Identity:
        user = self.cognito.admin_get_user(UserPoolId=self.pool_id, Username=username)
        sub = next(a["Value"] for a in user["UserAttributes"] if a["Name"] == "sub")
        return Identity(sub, user["Username"])

    def is_taken(self, username: str) -> bool:
        try:
            with _errors(UserNotFoundException=LookupError):
                self._find(username)
        except LookupError:
            return False
        return True

    def sign_up(self, username: str, email: str, password: str) -> None:
        with _errors(
            UsernameExistsException=UsernameTaken, InvalidPasswordException=PasswordRefused
        ):
            self.cognito.sign_up(
                **self._app(username),
                Password=password,
                UserAttributes=[{"Name": "email", "Value": email}],
            )

    def confirm(self, username: str, code: str) -> None:
        with _errors(
            CodeMismatchException=WrongCode,
            ExpiredCodeException=WrongCode,
            UserNotFoundException=WrongCode,
            NotAuthorizedException=WrongCode,  # already confirmed
        ):
            self.cognito.confirm_sign_up(**self._app(username), ConfirmationCode=code)

    def sign_in(self, username: str, password: str) -> Identity:
        app = self._app(username)
        with _errors(
            NotAuthorizedException=WrongCredentials,
            UserNotFoundException=WrongCredentials,
            InvalidParameterException=WrongCredentials,  # an empty name or password
            UserNotConfirmedException=NotConfirmed,
            PasswordResetRequiredException=WrongCredentials,
        ):
            answer = self.cognito.admin_initiate_auth(
                UserPoolId=self.pool_id,
                ClientId=self.client_id,
                AuthFlow="ADMIN_USER_PASSWORD_AUTH",
                AuthParameters={
                    "USERNAME": username,
                    "PASSWORD": password,
                    "SECRET_HASH": app["SecretHash"],
                },
            )
        # Without this, the password was right but Cognito wants another step we do not offer.
        # The tokens are not kept: our own session is what the browser gets.
        if "AuthenticationResult" not in answer:
            raise WrongCredentials
        return self._find(username)

    def send_reset_code(self, username: str) -> None:
        try:
            with _errors(
                UserNotFoundException=LookupError,
                InvalidParameterException=LookupError,  # no confirmed email, such as mock people
                NotAuthorizedException=LookupError,
            ):
                self.cognito.forgot_password(**self._app(username))
        except LookupError:
            pass  # saying so would reveal which accounts exist

    def reset_password(self, username: str, code: str, password: str) -> Identity:
        with _errors(
            CodeMismatchException=WrongCode,
            ExpiredCodeException=WrongCode,
            UserNotFoundException=WrongCode,
            NotAuthorizedException=WrongCode,
            UserNotConfirmedException=WrongCode,
            InvalidPasswordException=PasswordRefused,
        ):
            self.cognito.confirm_forgot_password(
                **self._app(username), ConfirmationCode=code, Password=password
            )
        return self._find(username)


def add_mock_account(cognito: Any, pool_id: str, username: str, password: str) -> str:
    """Create an account without an email address, or reuse it. Returns its permanent ID."""
    try:
        cognito.admin_create_user(UserPoolId=pool_id, Username=username, MessageAction="SUPPRESS")
    except cognito.exceptions.UsernameExistsException:
        pass
    cognito.admin_set_user_password(
        UserPoolId=pool_id, Username=username, Password=password, Permanent=True
    )
    user = cognito.admin_get_user(UserPoolId=pool_id, Username=username)
    return next(a["Value"] for a in user["UserAttributes"] if a["Name"] == "sub")
