# Contributing to MemoryLens

Thank you for your interest in contributing! Here's how to get started.

---

## 🛠️ Local Setup

### 1. Clone and enter the repo

```bash
git clone https://github.com/Yashkush06/MemoryLens.git
cd MemoryLens
```

### 2. Backend

```bash
cd memorylens
pip install -r requirements.txt
cp ../.env.example ../.env   # Edit .env and set MEMORYLENS_SECRET_KEY
python scripts/run_agent.py
```

### 3. Frontend

```bash
cd frontend
npm install
npm run dev
```

### 4. Electron (optional)

```bash
cd electron
npm install
npm start
```

---

## 🌿 Branching Strategy

| Branch | Purpose |
|--------|---------|
| `master` | Stable, production-ready code |
| `feature/...` | New features |
| `fix/...` | Bug fixes |
| `docs/...` | Documentation improvements |

---

## 🔁 Workflow

1. **Fork** the repository.
2. **Create a branch**: `git checkout -b feature/my-feature`
3. **Make your changes** and write clear commit messages.
4. **Push your branch**: `git push origin feature/my-feature`
5. **Open a Pull Request** targeting `master`.

---

## ✅ Code Guidelines

- **Python**: Follow [PEP 8](https://pep8.org/). Use type hints wherever possible.
- **TypeScript/React**: Use functional components and proper typing.
- **Commits**: Write descriptive messages — `fix: handle empty audio frames` rather than `fixed stuff`.
- **Tests**: Add tests for new backend functionality when possible.

---

## 🐛 Reporting Bugs

Use the [Bug Report](.github/ISSUE_TEMPLATE/bug_report.md) template when opening issues.

---

## 💡 Feature Requests

Use the [Feature Request](.github/ISSUE_TEMPLATE/feature_request.md) template when suggesting enhancements.

---

## 🔒 Privacy Note

MemoryLens is designed to be fully local. Please do not add any features that send user data to external servers without explicit opt-in.
