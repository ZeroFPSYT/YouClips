# -*- coding: utf-8 -*-
"""YouClips: abre el launcher.

    YouClips.pyw                          abre con la skin guardada
    python YouClips.pyw --skin Ambar      abre con una skin puntual
    python YouClips.pyw --listar-skins    muestra el catálogo y sale
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from launcher.arranque import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
