from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import AfterValidator, BaseModel, Field, SecretStr

from fraud_app.api.deps import COOKIE, Address, Services, SignedIn, Svc, User, current_cardholder
from fraud_app.auth.identity import NotConfirmed, UsernameTaken, WrongCode, WrongCredentials
from fraud_app.auth.sessions import MAX_SECONDS
from fraud_app.db.session import acting_as
from fraud_app.scoring.money import CURRENCIES
from fraud_app.scoring.places import find_place

router = APIRouter(prefix="/api")

QUARTER_HOUR = 15 * 60


def _valid_username(value: str) -> str:
    value = value.lower()
    if not 3 <= len(value) <= 20 or not set(value) <= set("abcdefghijklmnopqrstuvwxyz0123456789._"):
        raise ValueError("Use 3 to 20 letters, digits, dots or underscores.")
    return value


# Lowercased first, so Maya and maya are the same name.
Username = Annotated[str, Field(max_length=100), AfterValidator(_valid_username)]
NewPassword = Annotated[SecretStr, Field(min_length=10, max_length=128)]
Code = Annotated[str, Field(pattern=r"^[0-9]{6}$")]


class SignUp(BaseModel):
    username: Username
    email: Annotated[str, Field(max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")]
    password: NewPassword


class Confirm(BaseModel):
    username: Username
    code: Code


class Login(BaseModel):
    username: Annotated[str, Field(max_length=100)]
    password: Annotated[SecretStr, Field(max_length=128)]


class Forgot(BaseModel):
    username: Username


class Reset(BaseModel):
    username: Username
    code: Code
    password: NewPassword


class HomePlace(BaseModel):
    country: Annotated[str, Field(max_length=2)]
    city: Annotated[str, Field(max_length=100)]
    currency: Annotated[str, Field(max_length=3)]


def me_json(user: User) -> dict:
    return {
        "username": user.username,
        "role": user.role,
        "display_name": user.row["display_name"],
        "home": None
        if user.row["home_city"] is None
        else {
            "country": user.row["home_country"],
            "city": user.row["home_city"],
            "currency": user.row["home_currency"],
            "time_zone": user.row["time_zone"],
        },
    }


@router.get("/auth/username-available")
def username_available(username: Username, services: Svc, address: Address) -> dict[str, bool]:
    # Limited because it reveals which names exist. Sign-up itself gives the final answer.
    services.limits.use(f"names:{address}", 30, 60)
    return {"available": not services.sign_in.is_taken(username)}


@router.post("/auth/signup", status_code=201)
def sign_up(body: SignUp, services: Svc, address: Address) -> dict[str, str]:
    services.limits.use(f"signup:{address}", 10, 3600)
    try:
        services.sign_in.sign_up(body.username, body.email, body.password.get_secret_value())
    except UsernameTaken as error:
        raise HTTPException(409, "That username is taken.") from error
    return {"next": "confirm"}


def _limit_codes(services: Services, username: str) -> None:
    # A code has a million values and lasts 15 minutes, so five guesses are safe.
    services.limits.use(f"code:{username}", 5, QUARTER_HOUR)


@router.post("/auth/confirm", status_code=204)
def confirm(body: Confirm, services: Svc) -> None:
    _limit_codes(services, body.username)
    try:
        services.sign_in.confirm(body.username, body.code)
    except WrongCode as error:
        raise HTTPException(400, "That code is wrong or has expired.") from error


@router.post("/auth/login")
def login(
    body: Login, request: Request, response: Response, services: Svc, address: Address
) -> dict:
    username = body.username.strip().lower()
    limits = services.limits
    # Counted before checking, so parallel guesses cannot slip through.
    limits.use(f"login:{username}:{address}", 5, QUARTER_HOUR)
    limits.use(f"login-address:{address}", 30, QUARTER_HOUR)
    limits.use(f"login-name:{username}", 50, QUARTER_HOUR)
    try:
        identity = services.sign_in.sign_in(username, body.password.get_secret_value())
    except WrongCredentials as error:
        raise HTTPException(401, "Username or password is incorrect.") from error
    except NotConfirmed as error:
        raise HTTPException(403, "Enter the code we sent you first.") from error
    limits.reset(f"login:{username}:{address}")

    with services.pool.connection() as db:
        user_id = db.execute(
            "SELECT app_sign_in(%s, %s) AS id", [identity.sub, identity.username]
        ).fetchone()["id"]
    # Always a new session ID, so one planted in the browser earlier is useless.
    if old := request.cookies.get(COOKIE):
        services.sessions.end(old)
    response.set_cookie(
        COOKIE,
        services.sessions.start(user_id, identity.sub),
        max_age=MAX_SECONDS,
        path="/api",
        httponly=True,
        secure=services.settings.cookie_secure,
        samesite="lax",
    )
    with acting_as(services.pool, user_id) as db:
        row = db.execute("SELECT * FROM users WHERE id = %s", [user_id]).fetchone()
    return me_json(User(row["id"], row["username"], row["role"], row))


@router.post("/auth/logout", status_code=204)
def logout(request: Request, response: Response, services: Svc) -> None:
    if session_id := request.cookies.get(COOKIE):
        services.sessions.end(session_id)
    response.delete_cookie(COOKIE, path="/api")


@router.post("/auth/forgot", status_code=202)
def forgot(body: Forgot, services: Svc, address: Address) -> dict[str, str]:
    services.limits.use(f"forgot:{body.username}", 5, 3600)
    services.limits.use(f"forgot-address:{address}", 20, 3600)
    services.sign_in.send_reset_code(body.username)
    # The same answer whether or not the account exists.
    return {"message": "If that account exists, a code is on its way."}


@router.post("/auth/reset", status_code=204)
def reset(body: Reset, services: Svc) -> None:
    _limit_codes(services, body.username)
    try:
        identity = services.sign_in.reset_password(
            body.username, body.code, body.password.get_secret_value()
        )
    except WrongCode as error:
        raise HTTPException(400, "That code is wrong or has expired.") from error
    services.sessions.end_all(identity.sub)


@router.get("/me")
def me(user: SignedIn) -> dict:
    return me_json(user)


@router.put("/me/home", status_code=204)
def set_home(
    body: HomePlace, services: Svc, user: Annotated[User, Depends(current_cardholder)]
) -> None:
    try:
        place = find_place(body.country, body.city)
    except KeyError as error:
        raise HTTPException(422, "Choose a city from the list.") from error
    if body.currency not in CURRENCIES:
        raise HTTPException(422, "Choose a currency from the list.")
    with acting_as(services.pool, user.id) as db:
        db.execute(
            "UPDATE users SET home_country = %s, home_city = %s, home_currency = %s, "
            "time_zone = %s WHERE id = %s",
            [place.country, place.city, body.currency, place.time_zone, user.id],
        )
