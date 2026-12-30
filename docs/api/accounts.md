# Accounts and saved papers

Everyone signs in with an email and a password. An account sees only its own papers, notes, terms,
concept maps, podcasts, chats, collections and comparison results.

## After pulling this change

The database needs the new tables, otherwise nobody can sign in:

```powershell
docker compose -f compose.yaml -f compose.deployment.yaml exec api alembic upgrade head
```

**The first account that is created on a database gets every paper and collection that was already
there.** On a shared server, create your own account first. Later accounts start empty.

PDFs were not kept before this change. An older paper still has its notes, chat and results; upload
the same PDF once and it stays saved.

## Endpoints

| Method and path | Purpose |
|---|---|
| `POST /auth/register` | `{name, email, password}`; signs in too. 409 if the email has an account |
| `POST /auth/login` | `{email, password}`. 401 if either is wrong, 429 after 10 wrong passwords (15 minutes) |
| `POST /auth/logout` | Ends this session |
| `GET /auth/me` | The signed-in account, or 401 |
| `GET /papers?search=&offset=&limit=` | My papers, newest first: `{total, papers}` |
| `DELETE /papers/{paper_id}` | Deletes the paper and everything made from it, also in comparisons. 409 while a worker is using it |
| `GET /papers/{paper_id}/collections` | Names of the comparisons that contain the paper |
| `GET /papers/{paper_id}/file` | The PDF. 404 if it was added before PDFs were kept |
| `GET`, `PUT /papers/{paper_id}/saved-chat` | The last 50 messages of the chat of a paper |

Everything except `/auth/*`, `/health`, `/ready` and `/metrics` answers 401 without a session.

## How it works

- **Owner:** `papers.owner_id` and `collections.owner_id`. Everything else hangs from one of these.
  Two people who add the same PDF each have their own copy; one person still has it only once.
- **One check for all routes:** `require_access` in `app/accounts.py` looks at the IDs in the address.
  A record of somebody else answers 404, like one that does not exist. A route that takes paper IDs
  in its body must also call `require_own_papers`.
- **Passwords** are stored as scrypt hashes. **Sessions** last 30 days, in an HttpOnly, SameSite=Lax
  cookie; the database keeps only a hash of it.
- **Tests and scripts** that call the app inside their own process use `skip_accounts(app)`. The
  `scripts/check_*_persistence.py` scripts sign in with `FAHEMNI_EMAIL` and `FAHEMNI_PASSWORD`.

## Limits

- The app cannot send emails: an email address is not verified, and a forgotten password is changed
  by whoever runs the app: `docker compose exec api python -m app.reset_password student@example.com`
- Anyone who can open the website can create an account.
- Before putting the app online, serve it over HTTPS and set `COOKIE_SECURE=true` in `.env`.
- PDFs are kept in PostgreSQL, so backups contain them and grow with them.
- The general chat without a paper is not saved.
