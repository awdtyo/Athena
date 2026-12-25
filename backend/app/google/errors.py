"""Safe, typed errors for the Google integration.

Public messages never include tokens, client secrets, raw Google response
bodies or personal content. Every error maps to a stable machine-readable
code and HTTP status code.
"""

from __future__ import annotations


class GoogleError(Exception):
    """Base class for safe Google integration errors."""

    code = "google_error"
    status_code = 422
    public_message = "The Google request failed."

    def __init__(self, message: str | None = None, *, code: str | None = None) -> None:
        self.public_message = message or self.public_message
        if code:
            self.code = code
        super().__init__(self.public_message)


class GoogleNotConfiguredError(GoogleError):
    code = "google_not_configured"
    status_code = 409
    public_message = (
        "Google integration is not configured. Set google_enabled, the OAuth "
        "client ID/secret, and the public HTTPS base URL in the backend."
    )


class GoogleNotConnectedError(GoogleError):
    code = "google_not_connected"
    status_code = 409
    public_message = "No Google account is connected."


class GoogleReauthRequiredError(GoogleError):
    code = "google_reauth_required"
    status_code = 409
    public_message = (
        "Google authorization has expired or was revoked. Reconnect the Google "
        "account from the Integrations page."
    )


class GoogleServiceDisabledError(GoogleError):
    code = "google_service_disabled"
    status_code = 403
    public_message = "This Google service is not enabled in the configuration."


class GoogleFeatureDisabledError(GoogleError):
    code = "google_feature_disabled"
    status_code = 403
    public_message = "This Google write feature is not enabled in the configuration."


class GoogleConsentRequiredError(GoogleError):
    code = "google_consent_required"
    status_code = 409
    public_message = (
        "Data-sharing consent for this Google service has not been granted."
    )


class GoogleScopeMissingError(GoogleError):
    code = "google_scope_missing"
    status_code = 403
    public_message = (
        "The connected Google account has not granted the scopes required for "
        "this action. Reconnect Google and grant the enabled scopes, including "
        "Drive read access for Google Drive files."
    )


class GoogleAccessDeniedError(GoogleError):
    code = "google_access_denied"
    status_code = 403
    public_message = (
        "Google denied access to this resource for the connected account."
    )


class GoogleClassroomUnavailableError(GoogleAccessDeniedError):
    code = "google_classroom_unavailable"
    status_code = 403
    public_message = (
        "Google Classroom data is not available for this account. It may be "
        "disabled by your institution, account type, role, or Google API "
        "settings, or the granted scopes may not include Classroom."
    )


class GoogleNotFoundError(GoogleError):
    code = "google_resource_not_found"
    status_code = 404
    public_message = "The requested Google resource was not found."


class GoogleRateLimitError(GoogleError):
    code = "google_rate_limited"
    status_code = 429
    public_message = (
        "Google rate-limited this request. Try again later; nothing was changed."
    )


class GoogleUnavailableError(GoogleError):
    code = "google_unavailable"
    status_code = 502
    public_message = "Google could not be reached or did not respond in time."


class GoogleResponseTooLargeError(GoogleError):
    code = "google_response_too_large"
    status_code = 413
    public_message = "The Google response exceeded the configured size limit."


class GoogleAPIError(GoogleError):
    code = "google_api_error"
    status_code = 502
    public_message = "Google rejected the request or returned an invalid response."


class GoogleValidationError(GoogleError):
    code = "google_invalid_request"
    status_code = 422
    public_message = "The Google request arguments are invalid."


class GoogleConfirmationRequiredError(GoogleError):
    code = "google_confirmation_required"
    status_code = 409
    public_message = (
        "Explicit approval of the exact Google action is required before execution."
    )


class GoogleOAuthStateError(GoogleError):
    code = "google_oauth_state_invalid"
    status_code = 400
    public_message = (
        "The Google authorization response is invalid, expired, or was already used."
    )


class GoogleOAuthError(GoogleError):
    code = "google_oauth_failed"
    status_code = 400
    public_message = "Google authorization did not complete."


class GoogleTokenStoreError(GoogleError):
    code = "google_token_store_unavailable"
    status_code = 500
    public_message = "The protected Google token store is unavailable."
