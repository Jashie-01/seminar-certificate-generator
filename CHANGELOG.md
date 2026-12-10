# Changelog

Record notable features and fixes here so the team can track project changes.
Keep entries concise and mention relevant tests when applicable.

## Unreleased

### Added

- Added a downloadable attendee CSV template beside the admin upload control.
- Added visible labels to event creation and editing fields.
- Added a reusable modal for editing events and participants.
- Added self-hosted Inter fonts for the UI and generated certificates, including the font license.
- Added a sticky-header scroll area for event lists exceeding eight rows.
- Added event search by title, date, and hours, plus All dates, Upcoming, and Past filters.
- Added participant search, organization filtering, and a scrollable participant list.
- Added participant summary cards and an individual add flow that uses the certificate pipeline.
- Added single-use, expiring password setup links and a login-page request flow for participant accounts.
- Added inline certificate verification results, including status icons and submission without a page reload.
- Added a mobile hamburger menu with full-width, left-aligned participant navigation, replacing the identity line on small screens.
- Added a shared display for flashed success and validation messages.

### Changed

- Reworked the public landing page to match the mockup.
- Reframed the public landing page for seminar participants.
- Applied the landing-page visual shell to all non-admin pages while preserving the admin layout.
- Simplified the header brand to show only SertiPy.
- Replaced the account dropdown with a directly visible logout button.
- Set the public contact email to sertipy@gmail.com.
- Reorganized the participant dashboard into a single-column profile, summary, and certificates layout.
- Replaced the full footer on signed-in participant pages with a compact support link.
- Replaced inline event and participant editing controls with responsive modals.
- Kept event and participant Edit/Delete actions in a single row.
- Expanded event search controls to the table width.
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
- Moved the participant CSV upload link into a button at the top-right of the card.
- Prevented participant table values from wrapping by truncating overflow with ellipses.
- Placed the Verify button beside the certificate code input.
- Matched verification icons to the solid-color reference design.
- Removed the border from mobile hamburger icons.

### Fixed

- Made the signed-in user's name and role visible in the light header.

### Removed

- Removed the hero and About-section badges and extra statistics from the public landing page.
- Removed course and internal system details from public-facing landing page copy.
- Removed the visible label above event search while retaining its accessible name.
- Removed the shared footer from login and registration pages.
- Removed the standalone certificate verification template.
