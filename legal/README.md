# Legal texts / Textos legales

The texts a person reads before giving or refusing a permission, and the data protection policy.
Written in Spanish first; the English file says the same.

| Path | What it is | Shown at |
| --- | --- | --- |
| `policy/v{n}.es.md`, `policy/v{n}.en.md` | Data protection policy (Ley 1581 de 2012, Decreto 1377 de 2013) | `/privacidad/` (latest, Spanish) and `/privacidad/v{n}/` (archive) |
| `notices/advisor_profile/v{n}.{lang}.md` | Notice and checkboxes of the subsidy profile permission (`advisor_profile`) | The permission dialog in `/asesor/` |
| `notices/advisor_chat/v{n}.{lang}.md` | One-line notice under the advisor's message box | `/asesor/` |

Rules:

1. **A published version is never edited.** Any change, even a comma, is a new file `v{n+1}`.
   The notices are hashed (SHA-256 of the text after `normalize_notice`: Unicode NFC, `\n` line
   endings, no trailing spaces) and every consent event stores that hash: editing a published
   file would break the proof of what people saw. A test fails if a published hash changes.
2. A new version of `advisor_profile` asks for the permission again before the profile is sent.
3. In a notice, the lines that start with `- [ ] ` are the checkboxes, in order: first the
   permission, then the age confirmation. Everything above them is the notice. The hash covers
   the whole file.
4. The policy is not hashed, but each version stays published at `/privacidad/v{n}/`.
6. **Providers are named only in the policy.** The notices say "an artificial intelligence provider in the United States" and its retention, never a brand, so a provider change in the same conditions only needs a new policy version, announced on the site before the change. If the change alters what a notice says (the country, the retention or the purpose), the notice gets a new version and the permission is asked again.
5. The policy's three placeholders, `[dirección de correspondencia]`, `[teléfono]` and
   `[fecha de publicación]`, are filled before the first publication; the site build fails while
   any of them is left. Other brackets, such as "[dato sensible]" or Markdown links, are text.

Reviewed by the project owner, not by a lawyer. / Revisados por el dueño del proyecto, no por un
abogado.
