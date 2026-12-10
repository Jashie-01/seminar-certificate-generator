# Changelog

Record notable features and fixes here so the team can track project changes.
Keep entries concise and mention relevant tests when applicable.

## Unreleased

### Added

- Added a downloadable attendee CSV template beside the admin upload control.
- Added visible labels to event creation and editing fields.


### Changed

- Reworked the public landing page to match the mockup and removed the requested hero and About-section badges and extra stats.
- Reframed the public landing page for seminar participants and removed course and internal system details.
- Applied the landing-page visual shell to all non-admin pages while preserving the admin layout.
- Simplified the header brand to show only SertiPy.
- Replaced the account dropdown with a directly visible logout button.
- Set the public contact email to sertipy@gmail.com.
- Self-hosted Inter for the UI and generated certificates, with its SIL Open Font License included alongside the font files.
- Reorganized the participant dashboard into a single-column profile, summary, and certificates layout.
- Replaced the full footer on signed-in participant pages with a compact support link.
- Replaced inline event editing dropdowns with a reusable, responsive modal.
- Kept event Edit and Delete actions in a single row.
- Added a sticky-header scroll area for event lists exceeding eight rows.
- Added live event filtering by title, date, and hours.
- Removed the visible event-search label, expanded the search controls to table width, and added upcoming/past date filters.
- Right-aligned the admin event form's Save event button.
- Render certificate verification results within the landing page after submitting a code.
- Submit certificate verification without reloading or changing the user's scroll position.
- Place the Verify button beside the certificate code input.
- Show circular check and X icons for valid and invalid certificate results.
- Match verification icons to the solid-color reference design.
- Replace the participant identity line with a mobile hamburger menu for participant navigation.
- Remove the border from mobile hamburger icons.
- Style the participant mobile menu as a full-width, left-aligned dropdown.
- Keep authenticated participants on their dashboard when verifying certificates; send logged-out visitors to public verification.
- Preserve the dashboard scroll position when an authenticated participant submits a certificate code.

### Fixed

- Made the signed-in user's name and role visible in the light header.

### Removed

- Hid the shared footer on login and registration pages.
- Removed the standalone certificate verification template.
