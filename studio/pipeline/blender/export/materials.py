"""Material slot and author-channel transfer helpers."""


def material_slot_for_object(obj,entry):
    """Renderer/material slot represented by this one-draw reconstructed object."""
    submeshes=entry.get('official_submeshes') or []
    first=int(obj.get('efmi_draw_first',-1)); count=int(obj.get('efmi_draw_count',-1))
    if len(submeshes)>1:
        for slot,sub in enumerate(submeshes):
            try:
                if int(sub[1])==first and int(sub[2])==count:
                    return slot
            except (TypeError,ValueError,IndexError):
                pass
    try:
        return int(entry.get('material_slot',0))
    except Exception:
        return 0


def transfer_author_channels(ef, off):
    if len(ef.data.vertices) == 0 or len(off.data.vertices) == 0:
        return None
    ef_uv = ef.data.uv_layers.get('UV0')
    off_uv = off.data.uv_layers.get('UV0')
    if ef_uv is None or off_uv is None:
        return None

    def first_uvs(mesh, layer):
        result = {}
        for loop in mesh.loops:
            if loop.vertex_index not in result:
                uv = layer.data[loop.index].uv
                result[loop.vertex_index] = (round(uv.x, 5), round(uv.y, 5))
        return result

    off_uvs = first_uvs(off.data, off_uv)
    ef_uvs = first_uvs(ef.data, ef_uv)
    exact = {}
    positional = {}
    for index, vertex in enumerate(off.data.vertices):
        pos = tuple(round(x, 5) for x in vertex.co)
        key = (pos, off_uvs.get(index, (0.0, 0.0)))
        exact.setdefault(key, []).append(index)
        positional.setdefault(pos, []).append(index)

    matches = []
    exact_count = 0
    for index, vertex in enumerate(ef.data.vertices):
        pos = tuple(round(x, 5) for x in vertex.co)
        key = (pos, ef_uvs.get(index, (0.0, 0.0)))
        candidates = exact.get(key, [])
        chosen = candidates[0] if len(candidates) == 1 else None
        if chosen is not None:
            exact_count += 1
        else:
            candidates = positional.get(pos, [])
            if candidates:
                chosen = candidates[0]
        matches.append(chosen)

    coverage = exact_count / len(ef.data.vertices)
    if coverage < 0.8:
        return {'coverage': coverage, 'applied': False}

    def point_values(mesh, name, data_type):
        attribute = mesh.attributes.get(name)
        if attribute is None or attribute.domain != 'POINT' or attribute.data_type != data_type:
            return None
        if data_type == 'FLOAT_VECTOR':
            return [tuple(item.vector) for item in attribute.data]
        return [item.value for item in attribute.data]

    def write_points(mesh, name, data_type, values):
        attribute = mesh.attributes.get(name)
        if attribute is not None and (attribute.domain != 'POINT' or attribute.data_type != data_type):
            mesh.attributes.remove(attribute)
            attribute = None
        if attribute is None:
            attribute = mesh.attributes.new(name=name, type=data_type, domain='POINT')
        if data_type == 'FLOAT_VECTOR':
            for index, value in enumerate(values):
                attribute.data[index].vector = value
        else:
            for index, value in enumerate(values):
                attribute.data[index].value = value

    transferred = []
    for name, data_type in (('Tangent', 'FLOAT_VECTOR'), ('TangentSign', 'FLOAT'), ('SourceNormal', 'FLOAT_VECTOR')):
        source_values = point_values(off.data, name, data_type)
        if source_values is None:
            continue
        values = []
        for index, vertex in enumerate(ef.data.vertices):
            source_index = matches[index]
            if source_index is None:
                if data_type == 'FLOAT_VECTOR':
                    fallback = tuple(vertex.normal) if name == 'SourceNormal' else (0.0, 0.0, 0.0)
                    values.append(fallback)
                else:
                    values.append(1.0)
            else:
                values.append(source_values[source_index])
        write_points(ef.data, name, data_type, values)
        transferred.append(name)

    source_normals = point_values(off.data, 'SourceNormal', 'FLOAT_VECTOR')
    if source_normals is not None:
        from studio.pipeline.blender.export.transfer import record_normal_baseline
        normals = []
        for index, vertex in enumerate(ef.data.vertices):
            source_index = matches[index]
            normals.append(source_normals[source_index] if source_index is not None else tuple(vertex.normal))
        ef.data.normals_split_custom_set_from_vertices(normals)
        ef.data.update()
        record_normal_baseline(ef.data)
    return {'coverage': coverage, 'applied': bool(transferred), 'attributes': transferred}
