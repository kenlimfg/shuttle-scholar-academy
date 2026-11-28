# Project instructions

## Review before committing

Before every commit, read and run the available **Review Code** (`review-code`) skill. Apply its coding preferences during implementation as well as review.

1. Review the intended changes, including staged and unstaged edits and relevant new files. Check that the staged snapshot includes the final fixes.
2. Address actionable findings within the task's scope. Distinguish behavior defects, required readability changes, and coding preferences; explain any finding left open or not adopted.
3. Run checks appropriate to the fixes and review the resulting diff. Do not commit unresolved required findings unless the user explicitly accepts them.
4. Before committing, show the user the review comments and a concise account of what changed for each, its status, and relevant verification. Use session review comments when available. If no issues are found, say so explicitly.
5. Respect the user's commit instructions. A completed review does not override a request to wait or not commit; existing authorization otherwise remains valid without adding another approval requirement.

Keep review reports focused on concrete changes. Do not describe an unexecuted check as passed or a coding preference as a demonstrated runtime defect.
