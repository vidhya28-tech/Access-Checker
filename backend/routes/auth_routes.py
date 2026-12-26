
"""Authentication routes for Access-Checker."""

from flask import Blueprint, request, jsonify, session, current_app

from backend.db import query_one, execute_write
from backend.models.user_model import (
    create_user,
    create_password_reset_token,
    reset_password_with_token,
)
from backend.utils.security import (
    verify_password,
    generate_secure_token,
    send_email_if_configured,
    validate_email,
)

auth_bp = Blueprint("auth", __name__, url_prefix="/api/auth")


def response(message, status=200, **kwargs):
    return jsonify({"message": message, **kwargs}), status


def get_current_user():
    user_id = session.get("user_id")

    if not user_id:
        return None

    return query_one(
        """
        SELECT u.id, u.full_name, u.email, u.is_active,
               r.name AS role
        FROM users u
        JOIN roles r ON r.id = u.role_id
        WHERE u.id = %s
        """,
        (user_id,),
    )


# --------------------------------------------------
# REGISTER
# --------------------------------------------------

@auth_bp.route("/register", methods=["POST"])
def register():
    data = request.get_json(silent=True) or {}

    full_name = (
        data.get("full_name") or data.get("name") or ""
    ).strip()

    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""

    if not full_name or not email or not password:
        return response("Please fill in all required fields.", 400)

    if not validate_email(email):
        return response("Please enter a valid email address.", 400)

    if len(password) < 8:
        return response(
            "Password must contain at least 8 characters.", 400
        )

    existing = query_one(
        "SELECT id FROM users WHERE email = %s",
        (email,),
    )

    if existing:
        return response(
            "An account with this email already exists.", 409
        )

    try:
        # Public registration can never create an admin account.
        created_user = create_user(
            full_name=full_name,
            email=email,
            password=password,
            role_name="contributor",
        )

        if (
            not isinstance(created_user, dict)
            or not created_user.get("id")
        ):
            current_app.logger.error(
                "Invalid create_user return value."
            )
            return response(
                "Registration failed. Please try again.", 500
            )

        user_id = created_user["id"]

        # Email verification is disabled.
        execute_write(
            """
            UPDATE users
            SET is_email_verified = 1,
                email_verification_token = NULL
            WHERE id = %s
            """,
            (user_id,),
        )

        return response(
            "Registration successful. You can now sign in.",
            201,
        )

    except ValueError as exc:
        return response(str(exc), 400)

    except Exception:
        current_app.logger.exception("Registration failed")
        return response(
            "Registration failed. Please try again.", 500
        )


# --------------------------------------------------
# LOGIN
# --------------------------------------------------

@auth_bp.route("/login", methods=["POST"])
def login():
    data = request.get_json(silent=True) or {}

    email = (
        data.get("email") or data.get("username") or ""
    ).strip().lower()

    password = data.get("password") or ""

    if not email or not password:
        return response(
            "Email and password are required.", 400
        )

    user = query_one(
        """
        SELECT u.id, u.full_name, u.email, u.password_hash,
               u.is_active, r.name AS role
        FROM users u
        JOIN roles r ON r.id = u.role_id
        WHERE u.email = %s
        """,
        (email,),
    )

    password_match = (
        verify_password(user["password_hash"], password)
        if user else False
    )

    current_app.logger.warning(
        "LOGIN DEBUG: user_found=%s password_match=%s",
        bool(user),
        password_match,
    )

    if not user or not password_match:
        return response("Invalid email or password.", 401)

    if not user.get("is_active"):
        return response(
            "Your account is inactive. Contact the administrator.",
            403,
        )

    session.clear()
    session["user_id"] = user["id"]
    session["role"] = user["role"]

    return jsonify({
        "message": "Login successful.",
        "user": {
            "id": user["id"],
            "full_name": user["full_name"],
            "email": user["email"],
            "role": user["role"],
        },
    }), 200


# --------------------------------------------------
# LOGOUT
# --------------------------------------------------

@auth_bp.route("/logout", methods=["POST"])
def logout():
    if not session.get("user_id"):
        return response("You are already logged out.", 200)

    session.clear()

    return response("Logout successful.", 200)


# --------------------------------------------------
# CURRENT USER
# --------------------------------------------------

@auth_bp.route("/me", methods=["GET"])
def me():
    user = get_current_user()

    if not user:
        return response("Not authenticated.", 401)

    if not user.get("is_active"):
        session.clear()
        return response("Account is inactive.", 403)

    return jsonify({
        "authenticated": True,
        "user": {
            "id": user["id"],
            "full_name": user["full_name"],
            "email": user["email"],
            "role": user["role"],
        },
    }), 200


# --------------------------------------------------
# FORGOT PASSWORD
# --------------------------------------------------

@auth_bp.route("/forgot-password", methods=["POST"])
def forgot_password():
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip().lower()

    if not email or not validate_email(email):
        return response("Please enter a valid email address.", 400)

    user = query_one(
        """
        SELECT id, full_name, email
        FROM users
        WHERE email = %s AND is_active = 1
        """,
        (email,),
    )

    # Do not reveal whether an email is registered.
    if not user:
        return response(
            "If an active account exists, password reset instructions will be sent.",
            200,
        )

    try:
        token = create_password_reset_token(user["email"])

        if not token:
            return response(
                "Unable to create a reset link. Please try again.",
                500,
            )

            reset_url = (
            "https://access-checker-production.up.railway.app"
            + "/pages/forgot-password.html?token="
            + token
        )

        email_body = f"""
Hello {user['full_name']},

We received a request to reset your Access-Checker password.

Use the link below to reset your password:

{reset_url}

If you did not request this, you can ignore this email.
"""

        email_sent, message = send_email_if_configured(
            user["email"],
            "Access-Checker Password Reset",
            email_body,
        )

        if not email_sent:
            current_app.logger.error(
                "Password reset email failed: %s",
                message,
            )
            return response(
                "Unable to send reset email. Please try again later.",
                500,
            )

        return response(
            "If an active account exists, password reset instructions will be sent.",
            200,
        )

    except Exception:
        current_app.logger.exception("Forgot password failed")
        return response(
            "Unable to process the request. Please try again.",
            500,
        )


# --------------------------------------------------
# RESET PASSWORD
# --------------------------------------------------

@auth_bp.route("/reset-password", methods=["POST"])
def reset_password():
    data = request.get_json(silent=True) or {}

    token = (data.get("token") or "").strip()

    new_password = (
        data.get("new_password") or data.get("password") or ""
    )

    if not token or not new_password:
        return response(
            "Reset token and new password are required.",
            400,
        )

    if len(new_password) < 8:
        return response(
            "Password must contain at least 8 characters.",
            400,
        )

    try:
        success = reset_password_with_token(
            token, new_password
        )

        if not success:
            return response(
                "Reset link is invalid or expired.",
                400,
            )

        return response(
            "Password reset successful. Please sign in.",
            200,
        )

    except Exception:
        current_app.logger.exception("Reset password failed")
        return response(
            "Unable to reset password. Please try again.",
            500,
        )


# --------------------------------------------------
# EMAIL VERIFICATION (DISABLED)
# --------------------------------------------------

@auth_bp.route("/verify-email", methods=["GET"])
def verify_email():
    return response(
        "Email verification is currently disabled. You can sign in directly.",
        200,
    )


@auth_bp.route("/resend-verification", methods=["POST"])
def resend_verification():
    return response(
        "Email verification is currently disabled. You can sign in directly.",
        200,
    )

# --------------------------------------------------
# CSRF TOKEN
# --------------------------------------------------

@auth_bp.route("/csrf", methods=["GET"])
def csrf():
    token = session.get("_csrf_token")

    if not token:
        token = generate_secure_token()
        session["_csrf_token"] = token

    return jsonify({"csrf_token": token}), 200