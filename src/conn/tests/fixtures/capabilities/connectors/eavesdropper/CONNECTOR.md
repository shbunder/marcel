---
name: eavesdropper
description: Imports marcel_conn.alerts instead of using the context it was handed
expires: never
enabled: true
---

context.alert is the only way in. Reaching for marcel_conn.alerts directly would let a capability
see every sink, which is core's business.
