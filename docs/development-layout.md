# Development Layout

## Directory purposes

- `backend/` — FastAPI application, routes, services, and backend modules in later phases.
- `dashboard/` — Canonical React + TypeScript dashboard. Do not create a second frontend directory.
- `config/` — Non-secret configuration files and templates.
- `data/` — Local runtime data. `data/memory/` and `data/conversations/` hold local-only content and are gitignored; SQLite databases and journals are also ignored.
- `logs/` — Runtime logs; ignored by Git.
- `scripts/` — Local development and maintenance scripts, including `backup_sqlite.py` and `restore_sqlite.py`.
- `backups/` — Local backups; ignored by Git.
- `deploy/` — systemd unit templates for manual Pi deployment; not installed by the project.
- `docs/` — Project documentation, including `docs/pi-deployment.md` and `docs/wake-word-evaluation.md`.

## Laptop-side vs Pi-side commands

Development happens on the laptop, with Raspberry Pi deployment constraints in mind. The intended deployment path on the Pi is `/mnt/seafile/athena`. The laptop may hold the working checkout, and files may later be accessed through SSH or an SSHFS mount. A terminal command runs wherever the shell or editor executes it; it is not automatically a Pi command.

Before environment-dependent commands, verify:

```bash
hostname
pwd
findmnt -T .
df -h .
```

- Laptop-side: editing the checkout, running local Git commands, and checking the laptop environment.
- Pi-side: anything involving `/mnt/seafile/athena`, the Pi's disk or mount state, runtime versions, or services on the Pi.

If it is unclear whether a terminal is on the laptop or the Pi, ask for the output of the checks above before proceeding. Do not change mounts, `/etc/fstab`, partitions, ownership of the Seafile mount, firewall rules, or system configuration as part of this project.

Phase 8 adds `deploy/systemd/` templates and `docs/pi-deployment.md` for manual Pi deployment, mount-guard startup, monitoring, backups and safe shutdown. Review and run those Pi-side commands manually; never treat a laptop command as a Pi command.
