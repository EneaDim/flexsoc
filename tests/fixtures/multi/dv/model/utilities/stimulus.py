"""Independent QPSK waveform generator with continuous-time raised-cosine pulses."""
import numpy as np


def raised_cosine(t, beta=.35):
    """Evaluate the raised cosine including its removable singularities."""
    denominator = 1 - (2*beta*t)**2
    return np.divide(np.sinc(t)*np.cos(np.pi*beta*t), denominator,
                     out=np.full(t.shape, np.pi/4*np.sinc(1/(2*beta))), where=np.abs(denominator)>1e-10)


def qpsk(seed, offset, ppm, count=4096):
    """Return independent source symbols, sampled I/Q and true symbol positions."""
    rng = np.random.default_rng(seed)
    symbols = .35*(rng.choice([-1,1], count) + 1j*rng.choice([-1,1], count))
    step = 4*(1+ppm/1e6)
    time = (np.arange(int((count-1)*step-offset))+offset)/step
    index = np.floor(time).astype(int)
    samples = np.zeros(len(time), complex)
    for delta in range(-5,7):
        j = index+delta
        valid = (j>=0)&(j<count)
        samples[valid] += symbols[j[valid]]*raised_cosine(time[valid]-j[valid])
    return symbols, samples, np.arange(count)*step-offset
