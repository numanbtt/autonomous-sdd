# Pull request texts that work

## A feature with two open questions

**feat(orders): let customers cancel an order until it ships (#3)**

> Customers can now cancel an order themselves until it ships. What they paid is given back in full, and the products return to stock. Until now support did this by hand, every day.
>
> Closes #3 · 30 lines of code in 4 files, 166 lines of tests · touches money
>
> ## What I need from you
> Two answers, and a close look at one function. The rest follows how paying already works.
>
> **Please decide before this is merged:**
> 1. **May staff cancel a customer's order too?** For now: yes, as with paying.
> 2. **Does accounting need the amount in its monthly export?** For now: no, only that money went back.
>
> ## Try it
> 1. As a customer, order two mugs with the code `TEN` and pay → 22.50 is charged.
> 2. Cancel the order → it shows as cancelled, 22.50 is paid back, two mugs are back in stock.
> 3. Cancel it again → refused, and nothing changes.
>
> ## What behaves differently
> | Before | Now |
> |---|---|
> | An order is open, paid or shipped | It can also be cancelled, and stays visible to the customer |
>
> ## Look closely at
> - `cancelOrder` in `orders.service.ts`: one status check is all that prevents a second refund.
>
> ## How sure are we
> - The full check passes.
> - Three independent reviews (correctness, lost behaviour and security) found nothing that had to change.
> - Nobody has tried the accounting export: it isn't in this repository.

## A bug

**fix(search): find products whatever characters are typed (#1)**

> Searching for "Mug (blue" no longer ends in "Something went wrong". The search now takes every character as it is typed; before, brackets and stars had a special meaning, and a full stop found everything.
>
> Closes #1 · 8 lines of code in 1 file, 79 lines of tests
>
> ## What I need from you
> A quick check. One line of behaviour changes.
>
> ## Try it
> 1. Search for `Mug (blue` → the blue mug. This was the error.
> 2. Search for `.` → only products with a full stop in name or description.
>
> ## What behaves differently
> | Before | Now |
> |---|---|
> | `a\|b` found products with a or with b | It finds only that exact text |

## A big feature with four questions

**feat(reviews): let buyers review products and everybody read the reviews (#2)**

> Customers can now rate a product they bought: one to five stars and a short text. Everybody can read the reviews and sees the average. The mobile team needs this for its next version.
>
> Closes #2 · 98 lines of code in 4 files, 375 lines of tests · touches money and personal data
>
> ## What I need from you
> Four answers about the product, and a close look at what strangers get to see.
>
> **Please decide before this is merged:**
> 1. **Is it all right to show the first name?** For now: the name up to its first space. "Lovelace Ada" would show the last name.
> 2. **Is a limit of 1,000 characters fine?** For now: yes; longer texts are refused.
> 3. **One decimal for the average, and nothing instead of "0 stars" without reviews?** For now: yes.
> 4. **Can this go live while any signed-in customer can still open anybody's order?** For now: yes, though such an order could be matched with a review.

Four questions are the most one text can carry. With more, the product isn't decided yet: ask before you build.

## A refactor

**refactor(billing): work out totals in one place**

> Nothing changes for anybody. Totals were worked out in three places that had started to disagree about rounding; now there is one, so the next tax change happens once.
>
> 140 lines of code in 5 files · touches money
>
> ## What I need from you
> A close look: the point of this change is that no amount moves.
>
> ## Try it
> Nothing to see. All 212 invoices of the test data were calculated with the old and the new code, and every amount is the same.
>
> ## Look closely at
> - `roundHalfUp` in `totals.ts`: the export used to cut off instead of rounding. For amounts with half a cent this is the one place where they could differ.

## The same change, written badly and rewritten

Before, 1,039 words, starting like this:

> ## Decisions that need your eyes
> Made without a person while building this.
> | 2 | **Blocking.** Which audit entries does accounting get for a cancelled order, and do they hold the amount? | order.cancelled for every cancelled order, plus order.refunded when money goes back, both with the order id. No amount, as in all entries today. The second entry is there because … | spec.md AC1 and AC2, FR-AUD-001: event names, or an amount in the entry |

What was wrong with it:
- The reader learns on line ten what the change is about.
- The question takes sixty words and needs the spec to be understood.
- Ten criteria stand there in full, before the one function that matters.

The first text on this page is the same pull request, rewritten: less than a quarter of the length, and it can be answered in a minute.
