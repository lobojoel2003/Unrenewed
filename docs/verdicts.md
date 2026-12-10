# How verdicts are decided

The rules live in [`pipeline/src/unrenewed/verdict.py`](../pipeline/src/unrenewed/verdict.py),
a pure function with no database or OCR code, tested case by case in
[`test_verdict.py`](../pipeline/tests/test_verdict.py). This page explains them.

A verdict explains what the catalog record shows. It is not legal advice.

## The term of a 1931–1963 US copyright

1. **First term.** Copyright ran 28 years from publication. A work registered while still
   unpublished (class `EU`) ran from the date of registration.
2. **Renewal.** A second term was available only to someone who filed a renewal in the 28th
   year. Renewals are listed in the catalog volume for the year they were registered, so for a
   work published in year *Y* the renewal search covers the volumes for *Y* + 27 and *Y* + 28.
   A song published in 1938 is searched in the 1965 and 1966 volumes.
3. **Not renewed:** the copyright ended after the first term. The work has been in the public
   domain since *Y* + 28.
4. **Renewed:** the Copyright Act of 1976 and the Sonny Bono Act of 1998 extended the total to
   95 years. The work is protected until 31 December of *Y* + 95 and is free on
   1 January *Y* + 96.
5. **Everything 95 or more calendar years old** is in the public domain whatever its renewal
   status. On 1 January 2027 that reaches works published in 1931.

Renewals for works published 1931–1949 were filed from 1958 to 1977, in the catalog volumes
this project reads. Renewals filed from 1978 are in the Copyright Office's online public
records, and works published from 1964 were renewed automatically by the Copyright Renewal Act
of 1992; both are outside this catalog.

## Statuses

| Status | When |
| --- | --- |
| `public_domain` | Published *Y* with *Y* + 96 ≤ this year |
| `likely_public_domain` | US publication 1931–1949, both renewal years processed, no renewal cites the registration, no similar title renewed, entry read cleanly or proofread |
| `in_copyright` | A renewal is linked with score ≥ 0.85, or *Y* is 1964–1977 |
| `likely_restored` | Registered as published abroad (`EF`, `E for.`) and not renewed |
| `check` | A renewal year is not processed, a similar title was renewed, the date is unreadable, or OCR was uncertain and nobody has proofread the entry |
| `out_of_scope` | The renewal years fall outside 1958–1977 |

## Linking renewals to registrations

A renewal entry cites the original registration number and date, e.g.
`© 15Nov38; EP89964`. The linker ([`linking.py`](../pipeline/src/unrenewed/linking.py)):

- links on the number when the titles agree (score 1.0), or agree loosely within the same year
  (0.9);
- keeps a **weak** link (below 0.85) when the number matches but the title does not: one of
  them is probably misprinted or misread. Weak links never decide a verdict; they show up as
  possible matches;
- falls back to title + original date (score = similarity), then title within the year
  (lower), when the cited number is damaged.

Renewals of similar titles in the expected years that are not linked are shown on the record
page as **possible matches to compare**. If one is at least 60% alike, the verdict becomes
`check`.

## Warnings

| Code | Shown when | Why |
| --- | --- | --- |
| `later-arrangements` | Always, unless the entry is itself an arrangement | New arrangements, editions, translations and lyrics can have their own copyright |
| `arrangement` | The entry credits an arranger | The underlying song may have its own registration and renewal |
| `sound-recordings` | Always | Recordings are separate copyrights. Music Modernization Act (2018): recordings first published 1923–1946 are protected for 100 years, 1947–1956 for 110 years, 1957 to 14 February 1972 until 15 February 2067 |
| `uraa-restoration` | Registered as published abroad | The Uruguay Round Agreements Act restored, on 1 January 1996, copyright in foreign works that had lapsed for lack of renewal, if still protected at home |
| `film-or-show` | The entry mentions a film, picture, revue or show | The larger work's registration and renewal may matter too |
| `collection` | The entry mentions a folio, collection or album | A renewal of the whole collection (code `PCW`) can cover its songs |
| `ocr-confidence` | OCR was uncertain and nobody has proofread the entry | Fields may be misread |

## What the verdict cannot know

- Whether a song was published *before* the registration shown (an earlier publication starts
  the term earlier).
- Whether the song was published without a copyright notice before 1978, which put it in the
  public domain at once.
- Whether a renewal was filed under a different title or misprinted beyond recognition.
- Anything about copyright outside the United States.
