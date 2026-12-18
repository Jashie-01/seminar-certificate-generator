# Changelog

Record notable features and fixes here so the team can track project changes.
Keep entries concise and mention relevant tests when applicable.

## Unreleased

### Added

- Added an admin CSV formatter with delimiter detection, header cleanup, name/email normalization, blank and duplicate-email removal, and canonical `name,email,organization,student_id` output; includes download/reuse controls and unit tests.
- Added an on-demand Certificate of Appearance download for participants alongside each issued participation certificate, with attendance wording and participant access tests.
- Added a participant signature board with mouse, touchpad, and touch drawing; signatures are stored in SQLite and included in certificate previews and downloads.
- Added a circular Back to top control to the landing, Architecture, and Compare pages and the standalone Architecture document.
- Added Participant and Certificate domain models, six logged pipeline stages, and public Architecture and Compare pages.
- Added API authentication status handling and focused model, stage, API, and pipeline error tests.
- Added a Render Blueprint and expanded README coverage for architecture, APIs, configuration, sample data, testing, and course topics.
- Added an importable Postman API collection with authentication, role, validation, and seminar CRUD checks, plus instructions for local and Render testing.
- Added the team-provided Render URL and a clearly marked suggested contribution split for the three members.
- Added five supplied screenshot comparisons to the Compare page for key admin, public, and participant screens.
- Removed the personal branch name from comparison labels and documentation.
- Kept the Architecture and Compare page headings in normal document flow as standard cards instead of sticky headers.
- Moved Architecture and Compare links from public headers to the public footer.
- Removed the admin footer tagline and increased footer link contrast and visibility.
- Added admin profile editing and participant password change controls.
- Added dedicated participant certificate and Verify Code pages, with recent certificate links on the dashboard.
- Added separate Render seed passwords for sample admin and participant accounts, and documented free-tier data persistence limits.
- Added an admin pipeline diagram and grouped stage results, with older runs in a scrollable history.
- Added a participant Profile page to view and edit a participant's name, sign-in email, and organization.
- Added a Profile link after Events in the participant navigation.
- Added a reusable modal preview for actual issued certificate PDFs.
- Added a participant Profile page to view and edit a participant's name, sign-in email, student/member ID, and organization.
- Added a Profile link in participant navigation.
- Added a compact responsive floating HTML certificate-template preview with a blurred backdrop and a single X exit, without a text header; its accessible label clarifies that it is not the issued certificate image.
- Added tests for participant profile updates and certificate preview/download behavior.
- Added a downloadable attendee CSV template beside the admin upload control.
- Added visible labels to event creation and editing fields.
- Added a reusable modal for editing events and participants.
- Added an original blue-and-gold geometric design to generated certificates and the participant preview.
- Added live delivery-log search and filters, plus a modal for all failed deliveries.
- Added an authorized inline PDF preview route for actual issued certificates.
- Added self-hosted Inter fonts for the UI and generated certificates, including the font license.
- Added a sticky-header scroll area for event lists exceeding eight rows.
- Added event-title-only search, plus All dates, Upcoming, and Past date filters.
- Added participant search, organization filtering, and a scrollable participant list.
- Added participant summary cards and an individual add flow that uses the certificate pipeline.
- Added single-use, expiring password setup links and a login-page request flow for participant accounts.
- Added inline certificate verification feedback on the participant dashboard, showing valid or invalid results without leaving the page.
- Added a mobile hamburger menu with full-width, left-aligned participant navigation, replacing the identity line on small screens.
- Added a shared display for flashed success and validation messages.
- Added participant password setup instructions and a setup-page link to certificate emails.

### Changed

- Updated the attendee CSV template to contain only the canonical `name,email,organization,student_id` headers, without a sample attendee row.
- Replaced participant-owned signature capture with an admin-only signature manager for organizers and designated signatories; PDFs match saved PNGs to printed names and place them above the corresponding signatory.
- Updated the README, Compare page, test summary, and engineered test screenshot to the latest 83-test passing run.
- Replaced the README and Compare page test screenshots and test-results summary with the team's latest 82-test passing run.
- Removed the run date from the test-results summary and aligned README test instructions with its concise format.
- Constrained Compare page test-evidence screenshots to the result column width.
- Expanded the Architecture page into a detailed layered system map with component statuses, connection labels, pipeline stages, deployment flow, and runtime flows; synchronized the standalone document.
- Clarified that SertiPy is deployed on Render, marked the tested Brevo integration as live while noting the CSV sandbox default, and removed payment references from the Architecture page.
- Restored labeled light/dark theme toggles with saved preferences on the Architecture and Compare pages.
- Reworked the login page with a responsive split layout, Architecture and Compare links, guarded sample-account shortcuts, and inline login feedback.
- Changed certificate PDF filenames to use a sanitized seminar title.
- Changed certificate previews from an HTML mockup to the actual generated PDF in the reusable modal, with page-fit zoom and background scroll locking.
- Shortened the printed certificate footer to show the code and QR verification instruction; retained a manual-code fallback if QR generation fails.
- Improved mobile certificate card spacing and wrapping, kept dashboard actions on one row, and aligned the profile Save changes button with Change password.
- Simplified logged-in participant footers to show only the copyright notice.
- Styled the public-header Log in link as a gold primary button.
- Renamed the admin navigation item “Events & Templates” to “Events”.
- Added a collapsible hamburger menu for admin navigation on mobile.
- Changed batch generation progress to fill left-to-right and complete only after the server responds.
- Kept a single shared profile update notice instead of rendering a duplicate notice inside the profile card.
- Added the landing-page hamburger navigation to the public Home and Verify pages on mobile.
- Balanced the top and bottom spacing around the landing-page contact card.
- Moved public certificate verification off the landing page to its own `/verify` page, keeping the existing design and direct QR-code links.
- Display pipeline and delivery timestamps in Philippine time with a 12-hour AM/PM format while retaining UTC storage.
- Count CSV data rows as Acquire inputs and document Serve as the REST API and pages, without adding a pipeline stage or database column.
- Moved the admin verification heading into its form card, removed the page description, and right-aligned Verify.
- Applied compact circular verification result icons to the admin verification page.
- Refined certificates with larger typography and logo, borderless accents, a lower-left QR, and an underline below the participant name.
- Stacked the batch generator's upload, seminar setup, and generation steps vertically with clear readiness states.
- Kept delivery history and the resend queue on the dedicated Delivery Logs page instead of repeating them in Batch Generator.
- Reworked Delivery Logs into a full-width searchable table with status, seminar, and UTC date filters.
- Truncated long delivery-log values and added per-record detail modals.
- Opened Delivery Log certificate previews in a new tab while preserving the existing download behavior.
- Completely removed Student ID from the app and database; legacy CSV columns are ignored.
- Limited event text search to event titles; date and hours remain available in their respective columns and the date filter.
- Made the sample certificate PDF preview use the currently edited wording before it is saved.
- Added per-seminar signatory names and titles, with one- or two-person certificate layouts.
- Reworked the public landing page to match the mockup.
- Reframed the public landing page for seminar participants.
- Applied the landing-page visual shell to all non-admin pages while preserving the admin layout.
- Simplified the header brand to show only SertiPy.
- Replaced the account dropdown with a directly visible logout button.
- Set the public contact email to sertipy@gmail.com.
- Reorganized the participant dashboard with a wider profile panel beside the summary, above the certificates.
- Kept participant verification results outside the form card on both client-side checks and reloads, matching the public Verify layout.
- Sized the participant ID badge to its text and reduced unused space in the profile panel.
- Moved certificate actions to the right side of each certificate card and styled the verification link as a blue button.
- Made the Download PDF and View verification link buttons the same width.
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
- Sent participant Verify Code navigation to the dashboard's verification form, and linked certificate and public verification actions directly to the result section.
- Removed the Events link from participant navigation and account footer while keeping the Events module available to admins.

### Fixed

- Fixed UTF-8 bytes handling and made participant verification-card tests class-order independent.
- Made certificate PDF links download in the browser with a sanitized seminar-based filename.
- Made the signed-in user's name and role visible in the light header.

### Removed

- Removed participant signature capture and storage; participants no longer draw or provide signatures.
- Removed participant self-deactivation from the profile page and its route.
- Removed public self-registration; old `/register` links redirect to login and explain that organizers create participant accounts.
- Removed the hero and About-section badges and extra statistics from the public landing page.
- Removed course and internal system details from public-facing landing page copy.
- Removed the visible label above event search while retaining its accessible name.
- Removed the shared footer from the login page.
- Removed the standalone certificate verification template.
