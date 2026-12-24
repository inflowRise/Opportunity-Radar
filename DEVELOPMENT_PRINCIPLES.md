# General Development Principles

Project-neutral engineering defaults for reuse across repositories. Repository-specific instructions take precedence.

## 1. Understand the repository before changing it
- Read applicable repository instructions and project context, plus relevant documentation, configuration, tests, and neighboring code. Prefer direct repository tools and targeted reads.
- Establish the requested behavior, current behavior, constraints, and acceptance criteria. Follow existing conventions rather than introducing a new pattern unnecessarily.
- Make reasonable assumptions for ordinary ambiguity. Ask a focused question only when a requirement is genuinely unclear or an assumption creates unacceptable risk; stop before irreversible, security-sensitive, or materially behavior-changing decisions.

## 2. Keep changes minimal and complete
- Fix the root cause and cover the full requested scope. Preserve unrelated behavior; avoid opportunistic refactoring.
- Keep changes surgical, coherent, and reviewable. Prefer clear, explicit code and meaningful names over clever shortcuts.

## 3. Keep configuration and secrets safe
- Put deployment choices and tunable values in the repository's normal configuration layer. Maintain one source of truth for defaults.
- Store secrets only in environment variables or ignored local secret files. Never expose credentials, keys, personal identifiers, or production data in source code, documentation, logs, screenshots, or commits.
- Document new environment variables, dependencies, runtime assumptions, and deployment requirements in the appropriate setup documentation. Keep examples generic and safe to copy.

## 4. Preserve interfaces and handle failures explicitly
- Prefer backward-compatible changes. Before changing an interface, check callers, public APIs, CLI behavior, file formats, and persisted data. Use explicit migrations or compatibility adapters for unavoidable breaks.
- Do not hide failures with silent fallbacks or return success-shaped results for invalid input or failed operations. Provide errors with enough context to diagnose them.
- Handle expected failure modes explicitly, including invalid input, unavailable dependencies, timeouts, partial results, and retry limits. Catch only exceptions that can be handled correctly; report or re-raise unexpected failures. Keep concurrency, retries, and state transitions understandable and bounded.

## 5. Write maintainable code and manage dependencies deliberately
- Keep functions focused and inputs/outputs clear. Prefer typed interfaces and existing validation helpers where supported.
- Use constants for policy-bearing or reused values; a one-off literal is fine when naming it adds no clarity.
- Prefer the standard library or existing dependencies. Justify additions; follow the repository's version strategy; check licensing, maintenance, security, and platform compatibility; keep lockfiles and manifests synchronized.

## 6. Protect security, privacy, and platform boundaries
- Apply least privilege to credentials, permissions, network access, and repository automation. Validate and constrain external input, paths, URLs, identifiers, and command arguments.
- Avoid unnecessary collection or retention of personal or operational data; never log secrets or sensitive user/production data.
- Use platforms as intended. Do not repurpose CI, hosted services, or third-party limits as a production scheduler or hidden workaround.

## 7. Test the requirement and verify the result
- Run the smallest relevant test or check first, then the repository's normal full verification when appropriate. Add focused tests for new or fixed behavior, including important edge cases and failure paths.
- Test observable behavior and required output shapes. Do not weaken tests or change production behavior merely to make tests pass. Verify exact thresholds, migrations, error conditions, and platform assumptions when relevant.
- Inspect check output, re-read the requested outcome, and review the final diff for scope, naming, configuration, secrets, documentation consistency, accidental files, generated output, and unrelated changes.
- Report what changed, what was actually verified, and remaining limitations. Never fabricate repository state, file contents, results, citations, or test output, and never claim a check passed unless it completed successfully.

## 8. Keep documentation useful and accurate
- Update directly related documentation. Explain non-obvious decisions, not obvious actions; keep setup, configuration, examples, and operational assumptions accurate.
- Record important trade-offs, migrations, and safety boundaries where future developers will encounter them. Do not add planning documents or unrelated prose to the repository.

## 9. Use Git and releases safely
- Inspect the current branch and worktree before editing; preserve user changes. Never overwrite or discard uncommitted work without explicit approval.
- Do not rewrite shared history, force-push protected branches, bypass branch protection, or change repository protections or secrets without approval.
- Work on the integration branch or a focused feature branch. Use clear commit messages and required attribution trailers.
- Test before merging or releasing. When the project has a separate production worktree, verify the deployed branch afterward. Keep work and progress updates focused on the requested outcome; avoid unnecessary narration.
