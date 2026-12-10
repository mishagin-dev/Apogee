---
project: admin-panel
track: main
mode: new
current: M1
deadline:
ready-since:
---
# Roadmap

## M1 MVP: one operator handles a support request without SQL
- status: planned
- target: 1.0.0
- released-as:
- budget: 14d
- started:
- deadline:
- criteria-hash:
- depends: none

### Scope
- [ ] F-01 Sign in for one seeded admin
- [ ] F-02 Find a user by email or id
- [ ] F-03 See a user's subscription
- [ ] F-04 Block and unblock a user
- [ ] T-01 End-to-end test of the block path
- [ ] ~F-07 Remember the last search

### Deferred
- F-05 Roles → M2: one admin is enough to operate
- F-06 Audit log → M2: a single operator needs none
- F-08 Refunds → M2: done by hand through the provider until then
- F-09 Dashboard → Later: no request depends on it
- F-10 Custom themes → Never: no user asked

### Release criteria
- [ ] An operator signs in, finds a user by email and blocks them; the user's API call returns 403. cmd: `npm run e2e -- block-user`
- [ ] Unblocking restores access. cmd: `npm run e2e -- unblock-user`
- [ ] A wrong password is refused. manual: sign in with a wrong password → the form shows an error
- [ ] Extra 0. cmd: `true`
- [ ] Extra 1. cmd: `true`
- [ ] Extra 2. cmd: `true`
- [ ] Extra 3. cmd: `true`
- [ ] Extra 4. cmd: `true`

### Risks
- The panel reads the production database. mitigate: a read replica for every read
- No audit trail. accept: single operator until M2

### Exceptions

## M2 Team: two more people can use it safely
- status: planned
- target: 1.1.0
- released-as:
- budget: 14d
- started:
- deadline:
- criteria-hash:
- depends: M1

### Scope
- [ ] F-05 Roles: admin and support
- [ ] F-06 Audit log of every write
- [ ] F-08 Refund a payment

### Deferred
- none

### Release criteria
- [ ] A support role cannot refund. cmd: `npm run e2e -- roles`
- [ ] Every write is in the log with actor and time. cmd: `npm run e2e -- audit`
- [ ] A refund reaches the provider's sandbox. manual: refund a test payment → it shows as refunded in the sandbox

### Risks
- The sandbox differs from production. mitigate: one refund by hand before the release

### Exceptions

## Later
- F-09 Dashboard with charts

## Never
- F-10 Custom themes: no user asked
