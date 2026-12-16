# Reader search rules

Use these notes alongside the delivered `guide-search-engine` script. The sections follow the order of its functions. The excerpts preserve the longer implementation comments outside the file downloaded at first search. Short notes and safety priorities remain in the script.

For the data format and the checks for loss of a destination, see [Reader search projection](reader-search-projection.md). Run `node --test tests/reader.test.mjs` from the repository root to exercise the shipped search engine.

## Practice, location and consultation scope

### `practiceNameContext` and patient residence

```js
// First-person origin/residence clauses locate the patient, not the office.
// Remove only the matched occurrence: another practice-location clause remains.
```

### `ambiguousPracticeLookup` and qualifiers

```js
// Short direct lookups can include an unmarked name or location after
// the practice ("آدرس کلینیک زیبایی امید", "آدرس دکتر قزلباش لندن").
// Keep such a qualifier out of both contact shortcuts and lexical fallback.
// Match only the direct form so patient-origin and medical clauses stay intact.
```

### `foreignPracticeLocation` and prepositions

```js
// Explicit spatial qualifiers don't require a world-city whitelist. Ordinary
// "در", "تو" and "توی" can describe a channel/time; retain those cases
// and the patient's own origin before checking a practice-location clause.
```

### Phone and address requests

```js
// A physician address/phone lookup locates the practice even without the
// noun "office". Parse its spatial clause instead of enumerating cities.
```

### Map channels

```js
// Remove only map channels. Check the remaining request for a separate
// city or name, including bare qualifiers before or after the map.
```

### Consultation scope in `conflictingPracticeSubject`

```js
// An explicitly qualified consultation is not an unqualified request for
// this practice. Unknown domains don't inherit the published initial offer.
```

### Coordinated topics

```js
// Access words such as "cost" cannot authorize the rest of a named topic.
// Check the full qualified phrase, including coordinated subjects; keep
// ordinary contact wording and first-person residence separate from scope.
```

### Topic first

```js
// The subject can precede "online consultation": moving it must not turn
// an unrelated topic into access to this practice's initial screening.
```

## Query parsing and ranking in `createGuideSearch`

### Salutations

```js
// Only strip an address at a word boundary. Prefer the longest known
// author name, and never discard an unknown given name or a city.
```

### Translated headings

```js
// A translated title may itself begin or end with the doctor's name.
// Prefer the split that leaves the complete title intact.
```

### Query lifetime

```js
// Compile synonym, prefix and document-frequency work once per query.
// Never retain user queries after their owning object is discarded.
```

### Document frequencies

```js
// Many headings share the same parent path or alias. Reuse read-only
// fields within this build, but still count each document separately.
```

### Addressing the author

```js
// A name at either edge can address the author of a clinical question.
// Preserve explicit requests for providers, bookings and other people.
// Use indexed headings as well as conversational question forms, and let
// the original symptom/urgency rules resolve the remaining text first.
```

### Specialist selection

```js
// Exact specialist-selection headings outrank an unrelated broad
// provider shortcut. No override for an urgent or symptom destination.
```

### Unfamiliar words

```js
// An unfamiliar name can still reach the local office via the 50% lexical
// fallback. Do not drop an unknown word immediately after a title (or
// before the surname); keep clinical intent shortcuts independent.
```

### Names with ordinary meanings

```js
// Words such as پروانه are both common nouns and personal names.
// The order "title + given name + surname" disambiguates them here.
```

### Revision intent

```js
// A broad revision shortcut must not outrank a complete indexed title.
// Specific symptom and warning destinations take priority as before.
```

### Other cities

```js
// An explicit office search for another city must not fall back to
// the local address. Keep travel planning and clinical questions intact.
```

## Practice intent in `practiceIntent`

### Heading lookup

```js
// Match a question to a published heading. Only consume recognized words in
// a practice lookup. In particular, a city or personal name isn't filler.
```

### Combining cues

```js
// In conversational queries, two cues can identify a destination even
// when some words are new. Do not approximate proper names, places,
// registration numbers or questions about procedures.
```

### Current address

```js
// A current-address qualifier is not a clinic name. Preserve
// ambiguity if another name or an unrecognized location follows.
```

### Requests to make contact

```js
// A communication verb after the title is not the institution/person's
// name. Require the verb too: "کلینیک ارتباط تهران" remains a named place.
```

### Past study

```js
// Past study is an implicit question about this physician. An infinitive
// after "for" describes a prospective student's choice, not a credential.
```

### Authored information

```js
// A question about the practice's authored information can name a procedure
// without asking for procedure selection. Keep this narrow pass separate
// from generic contact: explicit clinical warnings are handled first.
```

### Preparation for appointments

```js
// Specific preparation/follow-up questions precede generic contact. Taking
// a photo before a visit is not a request to obtain an appointment.
```

## Clinical, licensing and contact decisions in `detectGuideIntent`

### Destination selection

```js
// Return a configured intent or an existing search record ID. The manifest
// supplies the actual destination and label. Never construct a clinic URL.
```

### Ownership and licenses

```js
// The disclosure licenses listed images/icons/posters, not complete videos.
// Resolve the owner of the requested media before practice-ownership cues.
// A physician mentioned elsewhere does not license another named source.
```

### Scope of permission

```js
// Colloquial rights questions must identify one of our image sources,
// without additional subjects, unrelated names, locations or symptoms.
```

### Media subject

```js
// Resolve only the requested media subject. Otherwise leave the ranking
// to the index so that a speaker's name does not imply a provider search.
```

### Candidacy

```js
// The candidacy section explicitly describes provision of this service.
// Keep diagnosis, adverse effects, brand and specialty questions separate.
```

### Pain and idioms

```js
// Only a complete candidacy question can use the idiom «به درد ... میخوره».
// Actual pain or other symptom wording must continue to the clinical rules.
```

### Compound words

```js
// Keep compound spellings and possessives together after emergency,
// correction and mixed-procedure intents have taken precedence.
```

### Visit requests

```js
// Explicit requests for a visit can include the topic of consultation.
// Restrict the entire phrase to booking vocabulary after clinical triage.
// Never infer availability, a service offer, another office or a location.
```

### Descriptive questions

```js
// Descriptive questions can omit the page's technical treatment name.
// Match their clinical subject; no provider or service offer is inferred.
```

### Initial consultations

```js
// A validated request to obtain initial consultation can name its service.
// The symptom, revision and clinical-safety priorities above still win.
```

### Local clinician selection

```js
// Keep the established local default for direct clinician searches.
// A product marked ایرانی does not name a destination.
```

## Translated requests in `localizedGuideTarget`

### Whole questions

```js
// Resolve copy from the translated guide, including its contact labels, to
// existing sections. Use whole normalized requests only. A prefix alone must
// not redirect a request for a different physician or branch to this office.
```

### Unsupported providers

```js
// Recognize only complete office lookups. A foreign city or another name
// must still disqualify the request even if other terms match.
```

## Fallback and exact headings in `selectGuideSearchResults`

### Repeated salutation

```js
// An exact translated profile question can itself contain the name.
// A repeated Persian salutation must not make it an unknown office.
```

### Third-party facilities

```js
// An unsupported location or a third-party clinic must not acquire our
// contact or profile merely because it shares a word with a heading.
```

### Recovering a complete heading

```js
// A location/subject filter may mistake an authored title for an
// unrelated practice lookup. Only recover an unambiguous complete title,
// before any name or location was stripped. Never displace an intent.
```
