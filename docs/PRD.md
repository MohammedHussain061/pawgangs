# Furever Product Requirements Document (PRD)

## Vision
A commercial smart pet identification platform connecting physical tags to a digital recovery service for pet owners and finders.

## Problem
Pet owners need reliable, privacy-first ways to recover lost pets. Current solutions lack integration between physical tags and digital recovery, and often compromise on privacy or security.

## Solution
Furever provides:
- Physical QR/NFC tags with unique serial numbers
- Digital pet profiles with privacy controls
- Finder experience without account requirements
- Recovery support with optional, explicit browser-location consent; location is not required for owner notification
- Owner notifications and scan history

## Key Features
- Multi-pet management with independent profiles
- Privacy-first data handling (medical info, contacts private by default)
- Tag inventory and activation workflow
- Finder validation with rate limiting and CAPTCHA
- Owner's verified primary phone number and WhatsApp contact are publicly displayed on a validated recovery profile; owner is informed of this before activation
- Emergency contacts remain private by default
- Scan events with coarse location (5km+) only when the finder explicitly grants browser location consent; IP fallback is disabled at MVP launch
- Push notifications for owners
- Account deletion and data export

## User Stories
### Pet Owner
- As an owner, I can register and manage multiple pets
- As an owner, I can claim tags and assign them to pets
- As an owner, I can control what information is public
- As an owner, I can view scan history and last-known areas
- As an owner, I receive notifications when a pet's tag is scanned

### Finder
- As a finder, I can scan a QR/NFC tag and enter the serial
- As a finder, I can see public pet information without an account
- As a finder, I can consent to location sharing for better recovery
- As a finder, I can contact the owner through permitted methods

## Success Metrics
- Tag activation rate > 80%
- Recovery rate > 60% within 24 hours of scan
- Owner notification delivery > 95%
- Finder session success rate > 98%
- Privacy and security controls verified against the approved India-first privacy requirements; GDPR applicability remains an open legal question if EU users are targeted

## Constraints
- No continuous GPS tracking (only scan location)
- No NFC-specific backend logic in MVP
- Data residency in India if possible
- Owner accounts must confirm they are 18 or older before account activation. Finders are anonymous and do not create accounts; no government-ID age verification is specified for this MVP.
