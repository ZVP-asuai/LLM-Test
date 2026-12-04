"""Мини-проверятель JSON Schema для тестов harness (без внешних зависимостей)."""
import re
import operator


def _type_ok(name, value):
    return {'object': lambda v: isinstance(v, dict), 'array': lambda v: isinstance(v, list),
            'string': lambda v: isinstance(v, str), 'boolean': lambda v: isinstance(v, bool),
            'null': lambda v: v is None,
            'integer': lambda v: isinstance(v, int) and not isinstance(v, bool),
            'number': lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)}[name](value)


def validate(schema, obj, path='$', root=None):
    """Возвращает список ошибок (пустой — объект соответствует схеме). Подмножество 2020-12:
    type, const, enum, pattern, minimum/exclusiveMinimum/maximum, minLength, required, properties,
    additionalProperties-схема, items, minItems/maxItems, contains, локальный $ref (#/$defs/...),
    allOf, anyOf, oneOf, not, if/then/else."""
    root = root if root is not None else schema
    errs = []
    if '$ref' in schema:
        node = root
        for part in schema['$ref'].lstrip('#/').split('/'):
            node = node[part]
        return validate(node, obj, path, root)
    types = schema.get('type')
    if types and not any(_type_ok(t, obj) for t in (types if isinstance(types, list) else [types])):
        return [f'{path}: ожидался тип {types}, получен {type(obj).__name__}']
    if 'const' in schema and obj != schema['const']:
        errs.append(f'{path}: ожидалось {schema["const"]!r}, получено {obj!r}')
    if 'enum' in schema and obj not in schema['enum']:
        errs.append(f'{path}: {obj!r} вне {schema["enum"]!r}')
    if isinstance(obj, str):
        if 'pattern' in schema and not re.search(schema['pattern'], obj):
            errs.append(f'{path}: {obj!r} не соответствует {schema["pattern"]!r}')
        if 'minLength' in schema and len(obj) < schema['minLength']:
            errs.append(f'{path}: короче {schema["minLength"]}')
    if isinstance(obj, (int, float)) and not isinstance(obj, bool):
        for key, test in (('minimum', operator.ge), ('exclusiveMinimum', operator.gt), ('maximum', operator.le)):
            if key in schema and not test(obj, schema[key]):
                errs.append(f'{path}: {obj!r} нарушает {key} {schema[key]}')
    if isinstance(obj, dict):
        errs += [f'{path}: нет обязательного поля {k}' for k in schema.get('required', []) if k not in obj]
        props = schema.get('properties', {})
        for k, sub in props.items():
            if k in obj:
                errs += validate(sub, obj[k], f'{path}.{k}', root)
        extra = schema.get('additionalProperties')
        if isinstance(extra, dict):
            for k, v in obj.items():
                if k not in props:
                    errs += validate(extra, v, f'{path}.{k}', root)
    if isinstance(obj, list):
        if 'minItems' in schema and len(obj) < schema['minItems']:
            errs.append(f'{path}: меньше {schema["minItems"]} элементов')
        if 'maxItems' in schema and len(obj) > schema['maxItems']:
            errs.append(f'{path}: больше {schema["maxItems"]} элементов')
        if 'items' in schema:
            for i, v in enumerate(obj):
                errs += validate(schema['items'], v, f'{path}[{i}]', root)
        if 'contains' in schema and not any(not validate(schema['contains'], v, path, root) for v in obj):
            errs.append(f'{path}: нет ни одного подходящего элемента (contains)')
    for sub in schema.get('allOf', []):
        errs += validate(sub, obj, path, root)
    if 'anyOf' in schema and not any(not validate(s, obj, path, root) for s in schema['anyOf']):
        errs.append(f'{path}: не соответствует ни одной ветке anyOf')
    if 'oneOf' in schema:
        branches = [validate(s, obj, path, root) for s in schema['oneOf']]
        if sum(not b for b in branches) != 1:
            errs.append(f'{path}: соответствует {sum(not b for b in branches)} веткам oneOf (нужна ровно одна): '
                        + ' | '.join(f'ветка {i}: ' + ('; '.join(b) or 'нет ошибок') for i, b in enumerate(branches)))
    if 'not' in schema and not validate(schema['not'], obj, path, root):
        errs.append(f'{path}: соответствует запрещённой схеме (not)')
    if 'if' in schema:
        errs += validate(schema['then'] if not validate(schema['if'], obj, path, root) else schema.get('else', {}),
                         obj, path, root)
    return errs
