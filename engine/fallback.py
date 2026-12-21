"""Portable surface estimates for installations without a native library."""

from array import array
from math import sqrt


def box_mean(values, w, h, radius, weights=None):
    """Summed areas keep the cost independent of the neighborhood size."""
    stride = w + 1
    sums = array("d", [0]) * (stride * (h + 1))
    counts = array("d", [0]) * len(sums)
    for y in range(h):
        total = count = 0
        for x in range(w):
            i = y * w + x
            a = weights[i] if weights is not None else 1
            total += values[i] * a
            count += a
            j = (y + 1) * stride + x + 1
            sums[j] = sums[j - stride] + total
            counts[j] = counts[j - stride] + count
    out = array("f", [0]) * (w * h)
    for y in range(h):
        top = max(0, y - radius) * stride
        bottom = min(h, y + radius + 1) * stride
        for x in range(w):
            left, right = max(0, x - radius), min(w, x + radius + 1)
            a, b, c, d = bottom + right, bottom + left, top + right, top + left
            out[y*w+x] = (sums[a] - sums[b] - sums[c] + sums[d]) / max(
                1, counts[a] - counts[b] - counts[c] + counts[d])
    return out


def slopes(field, normals, mask, w, h, r, gain):
    for i, active in enumerate(mask):
        if not active:
            continue
        y, x = divmod(i, w)
        j = 3 * i
        dx = field[i - min(x, r)] - field[i + min(w - 1 - x, r)]
        dy = field[i + min(h - 1 - y, r)*w] - field[i - min(y, r)*w]
        z = normals[j+2]
        nx, ny = normals[j] + z * dx * gain, normals[j+1] + z * dy * gain
        length = sqrt(nx*nx + ny*ny + z*z)
        normals[j:j+3] = nx / length, ny / length, z / length


def add_tones(pixels, normals, mask, w, h, radius, gain):
    values = array("f", ((19*pixels[i] + 183*pixels[i+1] + 54*pixels[i+2]) / 65280
                         for i in range(0, len(pixels), 4)))
    weights = bytearray(a if a > 10 else 0 for a in pixels[3::4])
    for r, fraction in ((4 * radius, 0.7), (radius, 0.3)):
        slopes(box_mean(values, w, h, r, weights), normals, mask, w, h, r, gain * fraction)


def contours(dist, normals, edges, mask, w, h, radius, depth, profile, gamma, sigma):
    # Two chamfer sweeps approximate Euclidean distances.
    for i in range(w*h):
        normals[i*3+2] = 1
        dist[i] = 0 if edges[i] else w + h
    for step in (1, -1):
        for i in (range(w*h) if step == 1 else reversed(range(w*h))):
            if not mask[i] or edges[i]:
                continue
            y, x = divmod(i, w)
            if 0 <= x-step < w:
                dist[i] = min(dist[i], dist[i-step] + 1)
            if 0 <= y-step < h:
                j = i - step*w
                dist[i] = min(dist[i], dist[j] + 1)
                if x:
                    dist[i] = min(dist[i], dist[j-1] + 1.4142)
                if x+1 < w:
                    dist[i] = min(dist[i], dist[j+1] + 1.4142)
    for i in range(w*h):
        d = min(1, dist[i] / radius) if mask[i] else 0
        dist[i] = sqrt(d * (2-d)) if profile == 0 else d ** (0.6 if profile == 1 else gamma)
    if sigma > 0.1:
        dist = box_mean(dist, w, h, max(1, round(sigma * 1.5)))
    slopes(dist, normals, mask, w, h, 1, 0.375 * depth * max(radius, 5))


def smoothstep(center, half_width, value):
    t = max(0, min(1, (value - center + half_width) / (2 * half_width)))
    return t * t * (3 - 2 * t)


def neighbors(i, w, n):
    if i % w:
        yield i-1
    if i % w != w-1:
        yield i+1
    if i >= w:
        yield i-w
    if i+w < n:
        yield i+w


def regions(flat, ink, w, h, span, threshold, flats, edges, field, control=None):
    """Portable counterpart to native/regions.h. Keep long ramps connected."""
    n = w*h
    count = 0
    labels = array("i", [0]) * n
    limit = (threshold * 255)**2
    top, bottom = h, 0
    for i in range(n):
        a = flat[4*i+3]
        field[4*i+3] = a if a > 10 else 0
        if a > 10:
            top, bottom = min(top, i//w), i//w
        if a <= 10 or ink[4*i+3] > 43:
            labels[i] = -1
    def difference(i, j):
        return sum((flat[4*i+c]-flat[4*j+c])**2 for c in range(3))

    def seeds():
        if flats:
            for i in range(n):
                if not labels[i] and sum(difference(i, j) < 9 for j in neighbors(i, w, n)) >= 3:
                    yield i
        yield from range(n)

    for seed in seeds():
        if labels[seed]:
            continue
        rank = control[4*seed] if control else 0
        queue = array("i", [seed])
        labels[seed] = seed+1
        perimeter = exterior = inked = 0
        for i in queue:
            border = (i % w == 0) + (i % w == w-1) + (i < w) + (i >= n-w)
            perimeter += border
            exterior += border
            for j in neighbors(i, w, n):
                if labels[j] == seed+1:
                    continue
                if not field[4*j+3]:
                    exterior += 1
                elif ink[4*j+3] > 43:
                    inked += 1
                elif (not labels[j] and (not control or control[4*j] == rank) and difference(i, j) <= limit
                      and (not flats or difference(seed, j) <= 2.25*limit)):
                    labels[j] = seed+1
                    queue.append(j)
                    continue
                perimeter += 1
        width = 2*len(queue) / perimeter
        stroke = sum(control[4*i+1] - control[4*i+2] for i in queue) if control else 0
        if not stroke and ((not rank and len(queue) < max(6, span**2 * 0.005))
                           or len(queue) < 3 or width < 1.1):
            for i in queue:
                labels[i] = -1
            continue
        count += 1
        enclosed = 1 - exterior/perimeter
        narrow = 1 - min(1, width/(0.13*span))
        size = sqrt(len(queue))/span
        lift = (1 - min(1, size)) * (
            0.45 + 0.35*enclosed + 0.12*inked/perimeter + 0.08*narrow)
        upper = (.5*(top+bottom) - sum(i//w for i in queue)/len(queue))/span
        lift += smoothstep(.36, .14, size)*max(-.10, min(.34, 1.25*upper))
        lift = max(0, min(1, .50 + smoothstep(.13, .06, size)*(lift - .50)))
        if rank:
            lift = .18*lift + .82*rank/255
        if stroke:
            lift += min(1, abs(stroke)/255)*((.99 if stroke > 0 else .01) - lift)
        for i in queue:
            field[4*i+1] = bool(rank or stroke)
            field[4*i] = int(255*lift + 0.5)
            field[4*i+2] = int(255*min(1, width/(0.1*span)))

    queue = array("i", (i for i in range(n) if labels[i] > 0 and any(
        labels[j] < 0 and field[4*j+3] for j in neighbors(i, w, n))))
    for i in queue:
        for j in neighbors(i, w, n):
            if labels[j] < 0 and field[4*j+3]:
                labels[j] = labels[i]
                field[4*j:4*j+3] = field[4*i:4*i+3]
                queue.append(j)
    votes = array("i", [0])*n
    for r in (1, max(2, int(span*.012))):
        for y in range(0, h-r, r):
            for x in range(0, w-r, r):
                i = y*w+x
                q = labels[i], labels[i+r], labels[i+r*w+r], labels[i+r*w]
                if min(q) <= 0:
                    continue
                for k, a in enumerate(q):
                    b, c = q[k-2], q[k-1]
                    if a == q[(k+1)%4] and a != b and a != c and b != c:
                        votes[a-1] += 2
                        votes[b-1] -= 1
                        votes[c-1] -= 1
    for i in range(n):
        if labels[i] > 0 and not field[4*i+1]:
            v = votes[labels[i]-1]
            field[4*i] = int(max(0, min(255, field[4*i]+50*v/(3+abs(v))+.5)))
        field[4*i+1] = 0
        if labels[i] > 0 and (
            (i % w and labels[i-1] > 0 and labels[i-1] != labels[i]) or
            (i >= w and labels[i-w] > 0 and labels[i-w] != labels[i])
        ):
            edges[i] = 1
    return count


def contacts(field, w, h, span):
    directions = ((1,0),(1,1),(0,1),(-1,1),(-1,0),(-1,-1),(0,-1),(1,-1))
    radius = max(3, min(72, span*.025))
    for i in range(0, len(field), 4):
        if not field[i+3]:
            continue
        y, x = divmod(i//4, w)
        total = 0
        for dx, dy in directions:
            horizon = 0
            d = 1
            while d < radius:
                sx, sy = x+d*dx, y+d*dy
                if not (0 <= sx < w and 0 <= sy < h):
                    break
                j = 4*(sy*w+sx)
                if not field[j+3]:
                    break
                delta = (field[j]-field[i])/255
                if delta > .025:
                    reach = radius*(.55 + .45*field[j+2]/255)
                    falloff = max(0, 1 - (1.4142 if dx and dy else 1)*d/reach)
                    horizon = max(horizon, falloff*smoothstep(.2225, .1975, delta)*field[j+3]/255)
                d *= 2
            total += horizon
        field[i+1] = round(255*min(1, total/3))


def light_ray(direction, span, volume, smooth):
    lx, ly, lz = direction
    lateral = sqrt(lx*lx + ly*ly)
    if lateral < .001 or volume <= 0:
        return
    scale = max(2, .065*span) * volume
    slope = max(.38, lz/lateral)
    reach = min(scale/slope, max(4, .12*span))
    distance = 1
    for _ in range(64):
        if distance > reach:
            break
        radius = .05 + .32*distance/reach if smooth else .018
        yield (round(distance*lx/lateral), round(-distance*ly/lateral),
               distance*slope/scale, radius)
        distance += max(1, distance*.09)


def tint_shadow(base, shade, i):
    b, g, r = base[i:i+3]
    value = (19*b + 183*g + 54*r) / 256
    mix = .24 + .35*(max(b,g,r) - min(b,g,r))/255
    for c in range(3):
        pigment = 83 + .74*(base[i+c] - value)
        shade[i+c] = round(max(0, min(255, shade[i+c] + mix*(pigment-shade[i+c]))))
    return .7 + .3*smoothstep(67.5, 57.5, value)
