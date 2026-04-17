# Password Reset Investigation

## When to use

Ticket involves login issues, password resets, or locked accounts.

## Steps

1. Search for the user in Okta by email address
2. Check if the account is active or suspended
3. Check last login timestamp — if never logged in, this may be an activation issue
4. If account is locked, unlock first, then trigger reset
5. If self-service reset is blocked, use admin reset flow
6. Verify the user's org-specific URL (e.g. {org}.qventus.com)

## Common pitfalls

- User may be on wrong tenant URL
- Activation emails expire after ~24 hours
- Reset links may land in spam/junk folder
