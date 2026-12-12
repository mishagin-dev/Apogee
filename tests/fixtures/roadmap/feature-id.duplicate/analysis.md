# Analysis: admin panel for a subscription service

## Goals
- G-01 Support handles a user's request without asking a developer to run SQL

## Features
- F-01 Sign in for one seeded admin
- F-02 Find a user by email or id
- F-03 See a user's subscription
- F-04 Block and unblock a user
- F-05 Roles: admin and support
- F-06 Audit log of every write
- F-07 Remember the last search
- F-08 Refund a payment
- F-09 Dashboard with charts
- F-10 Custom themes
- F-02 Find again

## Components
- C-01 Session and sign-in (serves F-01)
- C-02 Read access to the users database (serves F-02, F-03)
- C-03 Write path to the account service (serves F-04, F-08)

## Dependencies
- F-03 needs F-02
- F-04 needs F-02
- F-06 needs F-05
- external: sandbox account at the payment provider

## Risks
- R-01 The panel reads the production database: likely, a slow query hurts users

## Open questions
- Q-01 Does a refund need a second approval. answer by: M2
