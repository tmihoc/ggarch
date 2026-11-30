# Roadmap

1. Publish tagged releases and move downstream consumers (the `juju-*` docs
   repos pinning ggarch in `requirements.txt`) from raw commit pins to those
   tags. See [the juju-org migration plan](../meta-private/juju-org-migration-plan.md)
   for the current state of that work.
2. Preset API: let other projects register a style preset
   (`ggarch.register_preset("myco", ...)`) without patching the package.
3. `1.0`: freeze the grammar once it's stable enough (see the root
   [README](../README.md)'s Versioning section for the policy).

Track concrete actions in [todos](todos.md). These are intended outcomes,
not capabilities available today.
