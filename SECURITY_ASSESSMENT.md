# NetPulse Security Assessment

## Implemented Controls

- Passwords are hashed with Argon2; public API responses never include password hashes. Login failures for unknown users, incorrect passwords, and inactive accounts are generic.
- JWT bearer tokens use HS256 with a required environment-supplied signing key of at least 32 bytes and expire after 30 minutes. The key has no built-in development fallback.
- The API rechecks the user, active status, and current database role on each protected request. Both application validation and SQLite constraints/triggers restrict roles to `admin` and `viewer`. The username is unique.
- Admins can create devices and change status; viewers can only read protected device, analytics, alert, and simulated-probe endpoints. Frontend visibility is not the authorization boundary.
- Login loads the public `/auth/me` profile and retains the token in browser memory only. A 401 returns the user to login; a 403 shows a permission-specific message.
- Pydantic validates request data, SQLAlchemy binds queries, and login validation errors do not echo submitted credentials. Structured logs omit request bodies, tokens, and passwords.
- CORS allows configured explicit origins and restricted methods/headers without cookie credentials. Responses include `X-Content-Type-Options`, frame protection, `Referrer-Policy: strict-origin-when-cross-origin`, and `Cache-Control: no-store`; HSTS is sent only for HTTPS requests.
- SQLite initialization upgrades the legacy users table in place and preserves existing users, devices, and alerts. Existing invalid roles abort migration instead of being silently changed. Back up the database before initialization.
- The user seeder prompts without echo or accepts environment variables, validates password length, hashes passwords, and skips existing usernames without overwriting them.

## Remaining Limitations

- This is a local learning application. Deploying it requires HTTPS, protected persistent secrets, restricted file access, and operational monitoring.
- There is no login rate limiting, account lockout, multifactor authentication, password reset/change workflow, or administrative user-management UI.
- Sign-out removes the browser's in-memory token but does not revoke copies before expiry. Role changes and deactivation are enforced on subsequent API requests; key rotation invalidates all tokens.
- In-memory tokens reduce persistent storage exposure but remain vulnerable to malicious JavaScript running in the page. A full production content-security policy and independent security review are not implemented.
- The existing alert `device_id` relationship is not a declared database foreign key. CORS is not an authentication mechanism, and `create_all` plus the targeted users migration is not a general versioned migration system.
- On legacy databases, `created_at` represents migration time, not the original account creation time. The legacy SQLite column is backfilled and receives a trigger-based default rather than being rebuilt with a new NOT NULL constraint.