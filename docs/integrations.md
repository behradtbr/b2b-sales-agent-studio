# Integration contract and HubSpot mapping

## Completed calls

`POST /api/events` accepts an operator or separate ingress bearer token. JSON:

```json
{"event_id":"source-call-123","lead":{"email":"morgan@atlas.example","firstname":"Morgan","lastname":"Reed","company":"Atlas Manufacturing","jobtitle":"VP Operations","phone":""},"summary":"Prospect asked for a workflow review.","intent":"interested","next_step":"Sales team to confirm a time","opt_out":false}
```

Intent enum: interested, not_now, not_interested, opt_out, human_review. `opt_out` must agree with the intent. Stable event IDs are mandatory; retries use identical payloads. HTTP 202 means durably accepted locally; inspect `/api/deliveries` for remote delivery. HTTP 409 means the same ID has different content. Rehearsal endpoints implement the same handoff contract. The autonomous worker checks for queued events every 0.5 seconds while the API is running.

## HubSpot mode

Set `CRM_MODE=hubspot`, `CRM_TOKEN` to a private-app access token with the contact and activity permissions appropriate to your account. Provision the custom contact properties before the first delivery; test scopes against your sandbox. Contact upsert retrieves `/crm/v3/objects/contacts/{email}?idProperty=email`, then PATCHes the record. A missing contact is created using its unique email; a concurrent-create conflict is recovered by email lookup. Blank optional properties are omitted to preserve existing data. Do not remap the canonical email key away from `email` in HubSpot mode.

| Canonical field | Default contact property | Type |
|---|---|---|
| email / firstname / lastname / company / jobtitle / phone | Same name | Existing text properties |
| summary | sales_agent_summary | Multiline text |
| intent | sales_agent_intent | Text |
| next_step | sales_agent_next_step | Multiline text |
| opt_out | sales_agent_opt_out | Boolean |
| event_id | sales_agent_event_id | Text |

Contact properties hold the latest processed interaction. Full conversation history remains in immutable events and Call activities. Only true opt-out values are pushed; subsequent ordinary events must never clear a prior suppression. This application-level flag is not HubSpot's subscription-preference API. Sales operations must enforce the suppression in every external outreach channel too.

Call object: `hs_timestamp` = local event acceptance time; `hs_call_title` includes stable event ID; `hs_call_body` contains prospect evidence, intent and next step; status COMPLETED and direction OUTBOUND. Association type 194 links calls to contacts. No fabricated recording URLs or durations. For external source timestamps, extend the contract before production if event occurrence differs materially from ingestion time.

A timed-out Call creation leaves `call_creating` checkpoint. Search HubSpot manually for the event ID title. If a matching call exists, back up the database and set its verified call ID in the outbox receipt before retry; if confirmed absent, clear `call_creating`. Do not clear it merely because a search has not indexed the record yet. Use the reconciliation CLI rather than editing production JSON manually.

## Middleware mode

Set `CRM_MODE=middleware`, `CRM_URL=https://.../events`, `CRM_TOKEN`. The service POSTs a mapped `properties` object, canonical event and config version with `Idempotency-Key`. Destination must persist the key atomically with effects and return GET `/events/{event_id}` with exactly matching `properties`. No-loss and no-duplicate assertions depend on destination behavior and backups.

## ElevenLabs

Set `ELEVENLABS_API_KEY`; replace voice ID in the UI. Sample requests use `/v1/text-to-speech/{voice_id}` with explicit model, settings and dictionary locators. They do not mutate the remote default voice. Errors remain visible; failed samples are not retried automatically to avoid repeated credit usage.

## Primary references consulted

- [HubSpot contacts guide](https://developers.hubspot.com/docs/api-reference/legacy/crm/objects/contacts/guide)
- [HubSpot calls guide](https://developers.hubspot.com/docs/api-reference/legacy/crm/activities/calls/guide)
- [ElevenLabs create speech](https://elevenlabs.io/docs/api-reference/text-to-speech/convert)
- [ElevenLabs pronunciation dictionaries](https://elevenlabs.io/docs/eleven-api/guides/how-to/text-to-speech/pronunciation-dictionaries)

Contract tests use mock HTTP responses. They verify our request shapes and handling; they do not establish live account compatibility.
