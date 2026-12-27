# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.0] - 2026-12-27

### Added
- Initial public release
- Multi-agent YouTube video pipeline
- Three LLM agents (research, writer, review)
- Human approval gate (HITL) before upload
- CLI with guided and automated modes
- Topic suggestion and rating
- Script generation and revision
- Video production with Piper TTS (local voice)
- Thumbnail generation
- YouTube upload (private by default)
- SQLite video status tracking
- GitHub Actions CI (pytest)
- LICENSE, CONTRIBUTING, CODE_OF_CONDUCT, SECURITY

### Changed
- N/A

### Deprecated
- N/A

### Removed
- N/A

### Fixed
- N/A

### Security
- No upload tool available to agents
- Human approval required for all uploads
- Secrets kept in `.env` (gitignored)