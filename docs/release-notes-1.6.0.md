# Arkhimedes 1.6.0

This release adds administration and multi-server tools, member-specific tribe overlays, and
improvements to ARK tracking and server health. It includes all changes since
[Arkhimedes 1.5.2](https://github.com/DrMinken/Arkhimedes/compare/v1.5.2...v1.6.0).

## Added

- Admin sign-in and user accounts, with permissions, server controls, configurable tab visibility,
  mod management, and map downloads. The installer guides the initial admin account setup.
- Server clusters and searchable activity history, with server, cluster, player, event-type, and
  date filters plus CSV export.
- Split-screen kiosk mode for multiple servers, with cluster grouping.
- Personal tribe OBS overlays with member-specific links and admin-controlled map, event, breeding,
  and wild-taming information.
- Optional LivePositions wild-dino taming tracking, including progress and an estimated completion
  time. This feature is opt-in.

## Improved

- Personal overlays clear a member's map and notifications when they go offline.
- The dashboard checks GitHub Releases for newer stable versions and links to the release notes; it
  does not install updates automatically.
- ARK build checks show when a newer server build is available and link to the relevant official
  patch notes when available.
- Crafting totals count completed crafts rather than destination stack size.
- Performance charts mark a severe frame stall only when a frame takes longer than one second.
- Setup, admin, map, overlay, and update guidance has been refreshed, with new demo screenshots.
