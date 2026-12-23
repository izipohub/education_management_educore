# University sign-in

Students and staff can sign in to EduCore with the university's own accounts: Microsoft (Entra ID / Microsoft 365),
Google Workspace or Keycloak. ICT sets it up on **Integrations → University sign-in**. Code: `educore/access/sign_in.py`,
built on Frappe's social login.

1. Register EduCore with the provider as a web application. Use the **redirect address** EduCore shows for that
   provider, for example `https://educore.example.edu/api/method/frappe.integrations.oauth2_logins.login_via_office365`.
2. Enter the client ID and secret in EduCore. For Microsoft, also enter the directory (tenant) ID or domain; leave it
   empty to accept any Microsoft work or school account. For Keycloak, enter the realm's address, for example
   `https://id.example.edu/realms/university`.
3. Switch the provider on. The login page shows "Continue with …".

Rules:
- No account is ever made from the provider: the person must already have an EduCore account with the same email.
- **Email domains admitted:** when listed, an account outside them is turned back to the login page.
- **Passwords switched off:** everyone uses the provider. System Managers keep their password, for when the provider
  is down. Passwords can only be switched off once a provider is on.

Moodle, which signs in with EduCore (`docs/integrations/moodle.md`), then follows the same university account.
KodeBook and other systems can do the same once they support OpenID Connect.
