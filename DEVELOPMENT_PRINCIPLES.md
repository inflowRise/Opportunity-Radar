# General Development Principles

This document contains project-neutral engineering principles intended to be
copied into other repositories. Repository-specific instructions take
precedence; these principles fill in the general expectations that apply
across projects.

## 1. Understand Before Changing

- Read the relevant documentation, configuration, tests, and neighboring
  code before deciding on an implementation.
- Identify the requested behavior, existing behavior, constraints, and
  acceptance criteria.
- Follow established repository conventions. Do not introduce a new pattern
  when an existing one already solves the problem.
- Ask a focused question only when a requirement is genuinely ambiguous or
  when a reasonable assumption would create unacceptable risk.

## 2. Make the Smallest Complete Change

- Solve the root cause and the full requested scope.
- Preserve unrelated behavior and avoid opportunistic refactoring.
- Keep changes surgical, coherent, and easy to review.
- Prefer clear, explicit code over clever shortcuts.
- Use meaningful names for variables, functions, modules, and configuration.

## 3. Keep Configuration and Secrets Safe

- Keep deployment choices and tunable values in the repository's normal configuration layer.
- Use one source of truth for defaults and avoid duplicated operational values.
- Keep secrets in environment variables or a local ignored secret file.
  Never place credentials, keys, personal identifiers, or production data in
  source code, documentation, logs, screenshots, or commits.
- Document any new environment variable, dependency, runtime assumption, or
  deployment requirement in the appropriate setup documentation.
- Keep example configuration generic and safe for anyone to copy.

## 4. Preserve Interfaces and Behavior

- Prefer backward-compatible changes when possible.
- Check callers, public APIs, CLI behavior, file formats, and persisted data
  before changing an interface.
- Use explicit migrations or compatibility adapters when a breaking change is unavoidable.
- Avoid silent fallback behavior that hides failures. Surface errors with
  enough context to diagnose them.
- Do not return success-shaped results for invalid input or failed operations.

## 5. Write Reliable, Maintainable Code

- Keep functions focused and make their inputs and outputs clear.
- Prefer typed interfaces and existing validation helpers where the language
  supports them.
- Handle expected failure modes explicitly: invalid input, unavailable
  dependencies, timeouts, partial results, and retry limits.
- Use constants for policy-bearing or reused values. A one-off literal is
  acceptable when naming it adds no clarity.
- Avoid broad exception handling. Catch only exceptions that can be handled
  correctly, and re-raise or report unexpected failures.
- Keep concurrency, retries, and state transitions understandable and bounded.

## 6. Test the Requirement

- Run the smallest relevant test or check first, then the repository's normal
  full verification command when appropriate.
- Add focused tests for behavior that is newly introduced or fixed.
- Cover important edge cases and failure paths, not only the happy path.
- Prefer tests that verify observable behavior and required output shapes.
- Do not weaken tests or change production behavior merely to make a test
  pass.
- Verify exact thresholds, migrations, error conditions, and platform
  assumptions when those details are part of the requirement.

## 7. Protect Security and Privacy

- Apply least privilege to credentials, permissions, network access, and
  repository automation.
- Validate and constrain external input, paths, URLs, identifiers, and
  command arguments.
- Never log secrets or sensitive user or production data.
- Avoid unnecessary collection and retention of personal or operational data.
- Use platform features for their intended purpose. Do not bend CI, hosted
  services, or third-party limits into a production scheduler or hidden
  workaround.

## 8. Manage Dependencies Deliberately

- Prefer the standard library or an existing dependency before adding a new
  one.
- Add a dependency only when it provides clear, justified value.
- Pin or constrain versions according to the repository's existing dependency
  strategy.
- Check licensing, maintenance, security posture, and platform compatibility
  before adopting a dependency.
- Keep lockfiles and dependency manifests synchronized.

## 9. Document What Developers Need

- Update directly related documentation with code changes.
- Explain why a non-obvious decision exists; do not comment obvious actions.
- Keep setup, configuration, examples, and operational assumptions accurate.
- Record important tradeoffs, migrations, and safety boundaries where future
  developers will encounter them.
- Do not add planning documents or unrelated prose to the repository.

## 10. Use Git and Releases Safely

- Inspect the current branch and worktree before editing.
- Never overwrite or discard uncommitted work without explicit approval.
- Do not rewrite shared history, force-push protected branches, bypass branch
  protection, or change repository protections or secrets without approval.
- Keep work on the repository's integration branch or a focused feature
  branch.
- Review the diff for accidental files, secrets, generated output, and
  unrelated changes before committing.
- Use a clear commit message and include required attribution trailers.
- Test before merging or releasing, and verify the deployed branch afterward
  when the project has a separate production worktree.

## 11. Finish with Evidence

- Run the relevant checks and inspect their output.
- Re-read the requested outcome and confirm that the change satisfies it.
- Review the final diff for scope, naming, configuration, secrets, and
  documentation consistency.
- Report what changed, what was verified, and any remaining limitation.
- Never claim a check passed unless it actually completed successfully.

## 12. Agent and Assistant Execution

- Use repository instructions and project context before general principles.
- Inspect the current worktree and preserve existing user changes.
- Prefer direct repository tools and targeted reads over broad exploratory
  work.
- Make reasonable assumptions for ordinary ambiguity, but stop and ask when
  the decision is irreversible, security-sensitive, or materially changes
  behavior.
- Do not fabricate results, citations, file contents, test output, or
  repository state.
- Keep progress focused on the requested outcome and avoid unnecessary
  narration.
