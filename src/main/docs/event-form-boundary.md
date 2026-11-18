# Observed/notified form boundary for raw events

This is an adapter admission policy, not a measurement of instantaneous engine
event time. Hit/equip events contain neither a race nor a form generation. Their
callbacks copy the existing scalar IDs/flags and the last safe clock sample.
They never query current race, life, selection or 3D state. Papyrus activity
submission uses the same cached origin policy.

Each existing Runtime View owns its last game-task observation: eligible or
ineligible, ActorBase FormID and current race FormID. No second actor registry is
introduced. Only a safely observed eligible origin can create a creditable raw
receipt. An unknown first actor event is deliberately rejected until the normal
player/discovery collection observes it; this can lose an initial action. It is
unknown provenance, not proof that the actor was a wolf. Rejections have bounded
process counters and a warning at most once per ten seconds.

TESSwitchRaceCompleteEvent copies only its owned subject's FormID. In the pinned
SDK GetFormID is an inline read of that scalar field. Under the same Runtime
mutex used by receipt capture, the callback invalidates the cached View origin
and that participant's pending inbox origins immediately. It queues no later
engine lookup. Thus a receipt entering after that notification sees invalidated
admissibility until a game task observes the actor again. Current-epoch
notifications also fence the retained inbox while the session is starting,
before the first game task rebinds any View. Suspended/reverted/load-staging
states and old-world callbacks remain excluded. An identity, form or
eligibility change detected by game collection also invalidates pending origins,
including when numerical backpressure prevents ordinary clock advancement.

Invalidation is permanent for that receipt. Returning to the same human race
does not restore it. At numerical admission the captured eligible ActorBase/race
must match a current eligible game-task witness. The two participants of a hit
are checked independently: an invalid attacker does not erase a still-eligible
defender's block. All remaining eligible commands still enter Deferred through
the existing single atomic enqueueBatch; refusal retains the same FIFO head.

LPIN schema 2 adds two [state,base,race] arrays to each schema1 ten-field row.
States are unknown, eligible, ineligible and invalidated. Eligible v2 raw events
survive save/load, with actor/source/target and origin base/race IDs remapped.
A missing origin remap becomes invalidated. LPIN v1 decodes to explicit unknown
origins, which cannot receive credit; load records that limitation in the log.
No OS thread ID, pointer, handle or process-local session counter is persisted.
The independent LPST/LPDF/192-byte physiological codecs are unchanged.

Current writes use LPIN schema 3: a thirteenth field contains the optional frozen
five-scalar nutrition sample for food, or null. Only a safely classified and
registered food preparation can freeze it. Retries cannot overwrite it; origin
invalidation still denies credit. Schema 2 retains its captured origins while
migrating with an absent sample, and schema 1 retains unknown origins. Neither
old schema invents a historical hunger sample. See [nutrition.md](nutrition.md).

Existing world-generation guards reject late callbacks across suspend/revert.
Successful config replacement still resolves the prior inbox under old rules
before committing; refusal retains the previous configuration. A new config
clears cached View admissibility until its next safe observation. Already
accepted Deferred commands keep their original times, rules and save semantics.
The fence adds no new physiology formula, calendar sampling, pause/resume math,
SKEE key, output coefficient or ActorBase-weight write.

The policy is explicitly bounded by observed forms and delivered notifications.
It does not prove an instantaneous hidden human-wolf-human cycle or that every
engine mutation emits a notification. Fresh game qualification must cover those
notification/collection boundaries and record the unknown first-event limit.
