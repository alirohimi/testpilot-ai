# Three-journey synthetic suite

Save exactly three ordered journeys per project, each with an explicit safe-retry flag. Execute them through the existing isolated fixture browser worker, using a fresh browser context for every attempt and a single 30-second process budget. A single explicitly safe failing assertion may be retried once. Report every attempt and screenshot, retain the review and project authorization gates, and keep legacy projects working. Test suite validation, verdicts, isolation and desktop/mobile controls before reporting.
