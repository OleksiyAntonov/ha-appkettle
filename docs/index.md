<!--
SPDX-FileCopyrightText: 2026 Oleksiy Antonov
SPDX-License-Identifier: Apache-2.0
-->

# AppKettle for Home Assistant

Local-only Home Assistant integration for the AppKettle Wi-Fi kettle. It
uses the asyncio library
[`aioappkettle`](https://github.com/OleksiyAntonov/aioappkettle), which is
maintained and documented in its own repository. No cloud account or extra
service is needed; the integration talks to the kettle over the local network
only.

The [RFC-style protocol profile](https://oleksiyantonov.github.io/aioappkettle/protocol.html)
is maintained in the library repository, alongside its implementation and
requirements.

```{important}
This project is not made by, endorsed by or connected to iFavine, the former
maker of AppKettle. You use it at your own risk; it is provided "AS IS" under
the Apache License 2.0.
```

```{warning}
Status reading and basic commands have been checked on one kettle; other
checks remain open in the [traceability matrix](requirements/traceability.md).
Wi-Fi pairing and network configuration commands are unsupported; see
[Unsupported kettle commands](unsupported-commands.md).
```

```{toctree}
:caption: User guide
:maxdepth: 2

user-guide
```

```{toctree}
:caption: Development
:maxdepth: 2

requirements/index
design
unsupported-commands
development
versioning
```
