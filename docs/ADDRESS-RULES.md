# Keeping a place on an order or an address

These are the rules that CETECH's projects agreed on 31 December 2026, and that the owner approved the same day.
Anyone who uses the list can follow them.

1. **Words come first.** Country, region, town and area stand on the order as the customer saw them. No new release
   and no program changes them. Only a person who corrects the address does, and then rule 5 holds.
2. **An address without an ID is just as valid.** A place that isn't on the list can always be typed, and never stops
   an order. A missing ID says nothing about whether a shop delivers there.
3. **Everybody keeps an own copy of what they use,** and notes its release date (`releases/current/VERSION`). Who only
   stores the ID needs `regions.csv` and `old_ids.csv`, not the towns.
4. **An ID is never changed or given to another place.** `old_ids.csv` names the ID to use now. For a place that was
   withdrawn, that field is empty.
5. **ID and words must agree.** Whoever corrects the place replaces or removes the ID in the same step.
6. **The ID arrives with the order, and nobody types it.** It is the list's own `place_id`, such as `GH-AA-00584`, of the
   smallest place chosen: the area, else the town. It is sent only when the customer chose the place from the list, or
   when exactly one place fits what they typed. Never a guess.
7. **One name for the field: `cetech_place_id`.**

   | System | Where |
   |---|---|
   | Medusa | `shipping_address.metadata.cetech_place_id` |
   | WooCommerce | the order field `_shipping_cetech_place_id` |
   | ERPNext | an optional field on Address and on Warehouse |
   | PIM | an optional field beside its own place codes |

8. **The area stands first in the second address line,** in plain words. In the Medusa shops `; ` follows, then the rest,
   and a bus station keeps its label: `East Legon; Bus station: Circle; House 5`. In WooCommerce it is `Osu, Flat 3`.
   People read this line. No program takes the area or the ID out of it.
9. **One region table,** `regions.csv`. `Greater Accra` is the name that shops send. `GH-BA` (Brong-Ahafo) stays in it,
   marked as old. A changed spelling is announced before it happens. Nobody reads a region out of a place ID: some
   places moved to another region and kept theirs.
10. **The ID never decides whether two addresses are the same.** Orders from before stay as they are.
11. **A position in the list is the middle of a town or area, never a door.** No rider is sent there.
12. **The ID is part of a customer's address** and is erased together with it.
13. **The ID decides no price, delivery choice or tax.**

**Town above an area.** The last column of `packs/<CC>.zip` holds the ID of the town that a shop shows with an area, such
as Accra with Osu. Where it is empty, nobody has checked it: don't fill it from the map.

**Corrections** come as an [issue](https://github.com/WB-DevWorld/cetech-open-places/issues) with the place only, never a
customer's address. The answer is the next dated release.
