# Badminton coaching management

A scheduling and administration application for a badminton coach and his wife. The first proof of concept will demonstrate monthly planning, last-minute attendance changes, payments, and lesson costs using sample students.

The planning baseline was accepted on 28 November 2026. Business policies still requiring the coach's input are listed separately. Application development has not started.

## Planning documents

- [Requirements](docs/requirements.md): users, workflows, scope, and demonstration outcomes.
- [Architecture](docs/architecture.md): Angular 22, FastAPI, local storage, application layers, and Windows/macOS delivery.
- [Implementation plan](docs/implementation-plan.md): ordered tasks and acceptance checks.
- [Coach review](docs/coach-review.md): provisional business rules to validate together after the sample demonstration.

## Initial delivery

One packaged application runs on a Windows or macOS computer. Its browser and phones on the same local network share the same backend and records. The computer must remain awake and the application running. The demonstration uses sample data and local accounts.

The agreed technical baseline is Angular 22 with a FastAPI backend and SQLite for the local pilot, in one repository with explicit layers. Automated tests, readable code, concise documentation, backup/restore, and clean uninstall are part of delivery. Managed hosting, PostgreSQL migration, Google sign-in, and subscriptions are later phases.

The next planned work is [P01 in the implementation plan](docs/implementation-plan.md#milestone-1-local-application-foundation).
