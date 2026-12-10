# Changelog

Record notable features and fixes here so the team can track project changes.
Keep entries concise and mention relevant tests when applicable.

## Unreleased

### Added

### Changed

- Reworked the public landing page to match the mockup and removed the requested hero and About-section badges and extra stats.
- Reframed the public landing page for seminar participants and removed course and internal system details.
- Applied the landing-page visual shell to all non-admin pages while preserving the admin layout.
- Simplified the header brand to show only SertiPy.
- Replaced the account dropdown with a directly visible logout button.
- Set the public contact email to sertipy@gmail.com.
- Self-hosted Inter for the UI and generated certificates, with its SIL Open Font License included alongside the font files.
- Render certificate verification results within the landing page after submitting a code.
- Submit certificate verification without reloading or changing the user's scroll position.
- Place the Verify button beside the certificate code input.
- Show circular check and X icons for valid and invalid certificate results.
- Match verification icons to the solid-color reference design.
- Replace the participant identity line with a mobile hamburger menu for participant navigation.
- Remove the border from mobile hamburger icons.
- Style the participant mobile menu as a full-width, left-aligned dropdown.

### Fixed

- Made the signed-in user's name and role visible in the light header.

### Removed

- Hid the shared footer on login and registration pages.
- Removed the standalone certificate verification template.
