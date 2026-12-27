# UMG commands through the default SDK

Create Widget Blueprints from the folder candidate with `asset.open`, then `asset.apply`. The default base class is UserWidget. Query the target's Designer Palette and candidate prototype with `client.umg.widget_candidates(...)`; discover bindable delegates with `client.umg.widget_events_discover(...)`.

Use `asset.find` at the widget tree and graph positions for additions. Save the local `widgets.hjson` draft before querying events for new widgets. Distinct Unicode names can set the same property independently. UAI owns the identifiers. If an event query reports a widget property error, follow its returned file and key to edit that widget or slot.

`widget_events_discover` is read-only and reports its actual state layer. Use
`owner_item_ref="widget:<WidgetName>"` with the actual Widget name and the target
Widget Blueprint object path. A `stable_item_order` entry such as `item:<alias>`
is an ordering reference, not this command's event-owner selector. Use
only the current parent class, package, widget identity, and event fields;
nothing is guessed. Invalid inputs fail before mutation; reconcile an unknown
post-write state against the affected asset before continuing.

