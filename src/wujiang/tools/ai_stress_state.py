"""Private diagnostic snapshots; source and Python ABI are pinned by the audit.

Unlike gameplay persistence, these trusted local files may contain local skill
factories. Preserve their code, closures and aliases without changing heroes.
"""
from collections import deque
import dataclasses
import importlib
import io
import marshal
import pickle
import random
import types
import weakref


def _new_function(code, module, name, freevars):
    cells = tuple(types.CellType() for _ in range(freevars))
    return types.FunctionType(marshal.loads(code), importlib.import_module(module).__dict__,
                              name, None, cells or None)


def _function_state(function, state):
    defaults, kwdefaults, annotations, attributes, contents, qualname = state
    function.__defaults__, function.__kwdefaults__ = defaults, kwdefaults
    function.__annotations__ = annotations
    function.__dict__.update(attributes)
    function.__qualname__ = qualname
    for cell, (present, value) in zip(function.__closure__ or (), contents):
        if present:
            cell.cell_contents = value


class SnapshotPickler(pickle.Pickler):
    def reducer_override(self, value):
        if isinstance(value, types.FunctionType) and (
                '<locals>' in value.__qualname__ or value.__name__ == '<lambda>'):
            contents = []
            for cell in value.__closure__ or ():
                try:
                    contents.append((True, cell.cell_contents))
                except ValueError:
                    contents.append((False, None))
            state = (value.__defaults__, value.__kwdefaults__, value.__annotations__,
                     value.__dict__, contents, value.__qualname__)
            return (_new_function, (marshal.dumps(value.__code__), value.__module__,
                                   value.__name__, len(contents)), state, None, None,
                    _function_state)
        return NotImplemented


def dumps(value):
    stream = io.BytesIO()
    SnapshotPickler(stream, protocol=5).dump(value)
    return stream.getvalue()


loads = pickle.loads  # Old protocol-5 snapshots remain readable.


def state_differences(before, after, limit=20):
    """Value/order/mutable-alias comparison after a byte-witness mismatch.

    Pickle memoizes equal immutable objects by identity. Replacing a string by
    an equal string changes its bytes without changing game state. Do not hide
    real field changes, dictionary order changes, or mutable aliases instead.
    """
    changes, seen, forward, reverse = [], set(), {}, {}
    retained = []  # Temporary factory states must not recycle an identity.

    def changed(path, reason, left=None, right=None):
        changes.append(dict(path=path, reason=reason, before=repr(left)[:160], after=repr(right)[:160]))

    def visit(left, right, path):
        if len(changes) >= limit:
            return
        kind = type(left)
        if kind is not type(right):
            changed(path, 'type', kind, type(right)); return
        if left is None or kind in (str, int, bool, bytes, float, complex):
            a = left.hex() if kind is float else left
            b = right.hex() if kind is float else right
            if a != b:
                changed(path, 'value', left, right)
            return
        if isinstance(left, type):
            if left is not right:
                changed(path, 'class', left, right)
            return
        pair = id(left), id(right)
        if pair in seen:
            return
        seen.add(pair)
        retained.append((left, right))
        frozen = dataclasses.is_dataclass(left) and getattr(type(left), '__dataclass_params__').frozen
        slotted = any(base.__dict__.get('__slots__') for base in kind.__mro__)
        mutable = (isinstance(left, (dict, list, set, deque, bytearray, random.Random))
                   or (hasattr(left, '__dict__') or slotted) and not frozen)
        if mutable:
            if id(left) in forward and forward[id(left)] != id(right):
                changed(path, 'mutable alias split'); return
            if id(right) in reverse and reverse[id(right)] != id(left):
                changed(path, 'mutable alias merged'); return
            forward[id(left)], reverse[id(right)] = id(right), id(left)
        if isinstance(left, dict):
            keys, other = [k for k in left if k != '_battle_ref'], [k for k in right if k != '_battle_ref']
            if keys != other:
                changed(path, 'keys/order', keys, other)
            for key in keys:
                if key in right and key != '_battle_ref':
                    visit(left[key], right[key], path + '[' + repr(key) + ']')
        elif isinstance(left, (tuple, list, deque)):
            if len(left) != len(right):
                changed(path, 'length', len(left), len(right))
            for i, (a, b) in enumerate(zip(left, right)):
                visit(a, b, path + '[' + str(i) + ']')
        elif isinstance(left, (set, frozenset, bytearray)):
            if left != right:
                changed(path, 'value', left, right)
        elif isinstance(left, random.Random):
            visit(left.getstate(), right.getstate(), path + '.rng')
        elif isinstance(left, types.FunctionType):
            if left.__code__ != right.__code__:
                changed(path, 'function code')
            visit(left.__defaults__, right.__defaults__, path + '.defaults')
            visit(left.__kwdefaults__, right.__kwdefaults__, path + '.kwdefaults')
            visit(left.__dict__, right.__dict__, path + '.attributes')
            for i, (a, b) in enumerate(zip(left.__closure__ or (), right.__closure__ or ())):
                try:
                    va = a.cell_contents
                except ValueError:
                    va = ('empty-cell',)
                try:
                    vb = b.cell_contents
                except ValueError:
                    vb = ('empty-cell',)
                visit(va, vb, path + '.closure[' + str(i) + ']')
        elif isinstance(left, types.MethodType):
            visit(left.__self__, right.__self__, path + '.owner')
            visit(left.__func__, right.__func__, path + '.function')
        elif isinstance(left, weakref.ReferenceType):
            visit(left(), right(), path + '.referent')
        else:
            if hasattr(left, '__dict__'):
                visit(vars(left), vars(right), path)
            slots = []
            for base in kind.__mro__:
                declared = base.__dict__.get('__slots__', ())
                slots.extend((declared,) if isinstance(declared, str) else declared)
            for name in slots:
                if name in ('__dict__', '__weakref__'):
                    continue
                if hasattr(left, name) != hasattr(right, name):
                    changed(path + '.' + name, 'slot presence')
                elif hasattr(left, name):
                    visit(getattr(left, name), getattr(right, name), path + '.' + name)
            if not hasattr(left, '__dict__') and not slots and left != right:
                changed(path, 'opaque value', left, right)

    visit(before, after, 'battle')
    return changes
