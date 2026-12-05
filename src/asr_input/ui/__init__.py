"""UI layer package for ASR Input.

All modules in this package keep top-level imports pure Python (stdlib plus
lightweight packages like yaml/opencc) so importing UI helpers never pulls in
torch, numpy, soundfile, or CTranslate2 on the startup path.
"""
