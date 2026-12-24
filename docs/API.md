# API of Citation checker

Create a key on the account page and send it as `Authorization: Bearer <key>`. Errors have a `code` and a `message` that can be shown to people. A running service describes every field at `/docs`.

| Status | Meaning |
|---|---|
| 202 | Accepted; the result follows in the background |
| 401, 403 | Not signed in, or not allowed |
| 402 | A limit of the plan is reached |
| 404 | Not found, also for things of other customers |
| 409 | Somebody else changed it first |
| 422 | The input cannot be used; the message says why |
| 429 | Too many requests; `Retry-After` says how long to wait |

## Citation checker

| Route | What it does |
|---|---|
| `GET /api/v1/citation-checker/example` | An invented draft with invented sources, to try the product with. |
| `POST /api/v1/citation-checker/checks` | Runs in the background. Read the check until neither `status` nor `ai_status` is `working`. |
| `GET /api/v1/citation-checker/checks` | The newest first, with the number of citations per verdict. |
| `GET /api/v1/citation-checker/checks/{check_id}` | Its state, and how many citations have each verdict. |
| `DELETE /api/v1/citation-checker/checks/{check_id}` | Also deletes the draft, the sources and the results. |
| `GET /api/v1/citation-checker/checks/{check_id}/material` | The draft and sources as they were sent, for a check of a corrected draft. |
| `GET /api/v1/citation-checker/checks/{check_id}/citations` | In the order of the draft. |
| `POST /api/v1/citation-checker/checks/{check_id}/judgements` | The AI judges every citation that is `not-judged`. After a failure it goes on where it stopped. |

## Sign in

| Route | What it does |
|---|---|
| `POST /api/v1/auth/register` | Create an account and an organization. Always answers the same, also when the address is known. |
| `POST /api/v1/auth/verify` | Confirm an email address with the token from the message. |
| `POST /api/v1/auth/login` | Sign in and get the session cookie. |
| `POST /api/v1/auth/logout` | End this session. |
| `POST /api/v1/auth/request-reset` | Send a link for a new password, if the account exists. |
| `POST /api/v1/auth/reset` | Choose a new password with the token from the message. Ends every session. |
| `POST /api/v1/auth/accept-invitation` | Join an organization with the token from the invitation. |

## Account

| Route | What it does |
|---|---|
| `GET /api/v1/account/me` | Who is signed in, and for which organization. |
| `GET /api/v1/account/members` | The people in your organization. |
| `POST /api/v1/account/invitations` | Invite somebody by email. Needs the admin role. |
| `DELETE /api/v1/account/members/{user_id}` | Remove somebody from your organization. Needs the admin role. |
| `GET /api/v1/account/api-keys` | Your organization's API keys, without the keys themselves. |
| `POST /api/v1/account/api-keys` | Create a key for your own programs. It is shown only once. |
| `DELETE /api/v1/account/api-keys/{key_id}` | Make a key useless at once. |
| `GET /api/v1/account/ai-usage` | AI cost of your organization this month, and its limit. |
| `GET /api/v1/account/history` | The latest 100 changes to members, keys and plan. |
| `GET /api/v1/products` | The products of this service. |
