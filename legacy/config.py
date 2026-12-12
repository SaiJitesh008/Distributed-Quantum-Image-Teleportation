# Shared configuration for Distributed Quantum Bridge
import os

# Grid settings (Scaled to 8x8)
GRID_SIZE = 8 
NUM_QUBITS = 6 # log2(8^2) = 6

# Network settings
HOST = '127.0.0.1'
PORT = 65432

# Quantum settings
SIMULATOR = 'statevector_simulator'
