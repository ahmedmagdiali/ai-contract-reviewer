"""Email templates. Kept in code (two locales, one message) to avoid a template engine."""

from html import escape

from app.services.email.sender import OutgoingEmail

_COPY = {
    "en": {
        "subject": "{code} is your {app} sign-in code",
        "greeting": "Hello,",
        "intro_login": "Use this code to sign in to {app}:",
        "intro_register": "Use this code to confirm your email and finish creating your {app} account:",
        "expiry": "The code expires in {minutes} minutes and can be used once.",
        "ignore": "If you didn't request this, you can ignore this email. Nobody can sign in without the code.",
        "never_share": "Never share this code. We will never ask you for it.",
    },
    "ar": {
        "subject": "{code} هو رمز الدخول إلى {app}",
        "greeting": "مرحبًا،",
        "intro_login": "استخدم هذا الرمز لتسجيل الدخول إلى {app}:",
        "intro_register": "استخدم هذا الرمز لتأكيد بريدك الإلكتروني وإكمال إنشاء حسابك في {app}:",
        "expiry": "تنتهي صلاحية الرمز خلال {minutes} دقائق، ويُستخدم مرة واحدة فقط.",
        "ignore": "إذا لم تطلب هذا الرمز، يمكنك تجاهل هذه الرسالة. لا يمكن لأحد تسجيل الدخول دون الرمز.",
        "never_share": "لا تشارك هذا الرمز مع أحد. لن نطلبه منك أبدًا.",
    },
}

_APP_NAME = {"en": "Contract Reviewer", "ar": "مراجع العقود"}


def login_code_email(*, to: str, code: str, locale: str, ttl_minutes: int, registering: bool) -> OutgoingEmail:
    lang = locale if locale in _COPY else "en"
    copy = _COPY[lang]
    app = _APP_NAME[lang]
    intro = (copy["intro_register"] if registering else copy["intro_login"]).format(app=app)
    expiry = copy["expiry"].format(minutes=ttl_minutes)

    text = "\n\n".join(
        [copy["greeting"], intro, code, expiry, copy["never_share"], copy["ignore"]]
    )

    direction = "rtl" if lang == "ar" else "ltr"
    align = "right" if lang == "ar" else "left"
    paragraph = f'<p style="margin:0 0 16px;font-size:15px;line-height:1.6;color:#1f2937;text-align:{align}">'
    muted = f'<p style="margin:0 0 8px;font-size:13px;line-height:1.6;color:#6b7280;text-align:{align}">'
    html = f"""<!doctype html>
<html lang="{lang}" dir="{direction}">
<body style="margin:0;padding:24px;background:#f5f7fa;font-family:-apple-system,'Segoe UI',Tahoma,Arial,sans-serif">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0">
    <tr><td align="center">
      <table role="presentation" width="100%" style="max-width:480px;background:#ffffff;border:1px solid #e5e7eb;border-radius:12px" cellpadding="0" cellspacing="0">
        <tr><td style="padding:32px" dir="{direction}">
          <p style="margin:0 0 24px;font-size:16px;font-weight:600;color:#1e3a8a;text-align:{align}">{escape(app)}</p>
          {paragraph}{escape(copy["greeting"])}</p>
          {paragraph}{escape(intro)}</p>
          <p dir="ltr" style="margin:8px 0 24px;font-size:32px;font-weight:700;letter-spacing:8px;color:#111827;text-align:center;font-family:'SFMono-Regular',Menlo,Consolas,monospace">{escape(code)}</p>
          {paragraph}{escape(expiry)}</p>
          {muted}{escape(copy["never_share"])}</p>
          {muted}{escape(copy["ignore"])}</p>
        </td></tr>
      </table>
    </td></tr>
  </table>
</body>
</html>"""

    return OutgoingEmail(to=to, subject=copy["subject"].format(code=code, app=app), text=text, html=html)
