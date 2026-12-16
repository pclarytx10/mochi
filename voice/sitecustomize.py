# Goes in /opt/kokoro-rocm/app/tune/. Without it each new sentence length takes seconds on AMD.
import torch
torch.backends.cudnn.enabled = False  # skip MIOpen, which re-tunes for every new length
