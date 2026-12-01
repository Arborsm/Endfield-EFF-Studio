"""Mesh transfer and pre-export preparation helpers for EFMI exports."""
from pathlib import Path
import zlib


def normal_state_crc(mesh) -> str:
    """Fingerprint Blender's evaluated corner normals matching EFF_Blender's normal_state_crc."""
    import numpy as np
    count = min(len(mesh.loops), len(mesh.corner_normals))
    indices = np.empty(len(mesh.loops), dtype=np.int32)
    normals = np.empty(len(mesh.corner_normals) * 3, dtype=np.float32)
    mesh.loops.foreach_get('vertex_index', indices)
    mesh.corner_normals.foreach_get('vector', normals)
    records = np.empty(count, dtype=[('vertex', '<u4'), ('normal', '<f4', (3,))])
    records['vertex'] = indices[:count]
    records['normal'] = normals.reshape(-1, 3)[:count]
    return '%08x' % (zlib.crc32(records) & 0xFFFFFFFF)


def record_normal_baseline(mesh) -> str:
    """Store EFF_Blender's lossless-normal baseline CRC so SourceNormal is preserved on export."""
    crc = normal_state_crc(mesh)
    mesh['eiem_normal_baseline_crc'] = crc
    return crc


def filter_unmodified_targets(bound, target_token, find_official, switchable, coverage_by_obj, overrides_by_obj):
    bound_by_target={}
    for obj in bound:
        bound_by_target.setdefault(target_token(obj),[]).append(obj)
    skipped_unmodified_targets=[]
    filtered_bound=[]
    for token,objs in bound_by_target.items():
        if len(objs)==1:
            obj=objs[0]
            off=find_official(token)
            if (not obj.hide_render
                and obj.name not in switchable
                and not obj.get('efmi_colour_variable')
                and not obj.get('efmi_colour_conditions_json')
                and not obj.get('efmi_ttl_draw')
                and not overrides_by_obj.get(obj.name,False)
                and len(obj.data.polygons)==len(off.data.polygons)
                and coverage_by_obj.get(obj.name,0.0)>=0.90):
                skipped_unmodified_targets.append({'target_token':token,'object':obj.name,'official_object':off.name,'coverage':coverage_by_obj.get(obj.name,0.0)})
                continue
        filtered_bound.extend(objs)
    bound=filtered_bound
    if skipped_unmodified_targets:
        print('SKIPPED_UNMODIFIED_TARGETS',len(skipped_unmodified_targets),[x['target_token'] for x in skipped_unmodified_targets])
    return filtered_bound, skipped_unmodified_targets


def restore_vanilla_hairt_passes(bound, target_token, find_official, overrides_by_obj, coverage_by_obj, switchable):
    hairt_pair_additions=[]
    for obj in list(bound):
        if obj.get('efmi_colour_variable') or obj.get('efmi_colour_conditions_json') or obj.get('efmi_ttl_draw'):
            continue
        if overrides_by_obj.get(obj.name,False):
            continue
        off=find_official(target_token(obj))
        if len(off.material_slots)<2:
            continue
        slot1_mat=off.material_slots[1].material
        if slot1_mat is None or 'hairt' not in slot1_mat.name.lower():
            continue
        if len(obj.data.polygons)!=len(off.data.polygons) or coverage_by_obj.get(obj.name,0.0)<0.90:
            continue
        if len(obj.data.materials)<2:
            continue
        dup=obj.copy()
        dup.data=obj.data.copy()
        dup.name=(obj.name[:52]+'__hairt')[:60]
        link_collection=obj.users_collection[0] if obj.users_collection else bpy.context.scene.collection
        link_collection.objects.link(dup)
        for poly in dup.data.polygons:
            poly.material_index=1
        if obj.name in switchable:
            switchable[dup.name]=switchable[obj.name]
        dup.hide_render=obj.hide_render
        try: dup.hide_set(False)
        except Exception: pass
        hairt_pair_additions.append(dup)
        print('RESTORED_VANILLA_HAIRT_PASS',obj.name,'->',dup.name,slot1_mat.name)
    return hairt_pair_additions


def sanitize_vertex_groups(bound, arm, official_by_component):
    arm_bone_names={b.name for b in arm.data.bones}
    skin_sanitized_reports=[]
    for obj in bound:
        bad_groups=[g for g in list(obj.vertex_groups) if g.name not in arm_bone_names]
        if not bad_groups:
            continue
        valid_groups=[g for g in obj.vertex_groups if g.name in arm_bone_names]
        fallback_group=valid_groups[0] if valid_groups else None
        if fallback_group is None:
            cid=int(obj['efmi_component'])
            off_obj=official_by_component.get(cid)
            off_bone=next((g.name for g in (off_obj.vertex_groups if off_obj else []) if g.name in arm_bone_names),None)
            if off_bone:
                fallback_group=obj.vertex_groups.new(name=off_bone)
        bad_indices={g.index for g in bad_groups}
        reassigned=0
        for v in obj.data.vertices:
            has_valid=any(gr.group not in bad_indices and gr.weight>0.0 for gr in v.groups)
            if not has_valid and fallback_group is not None:
                fallback_group.add([v.index],1.0,'REPLACE')
                reassigned+=1
        bad_names=[g.name for g in bad_groups]
        for g in bad_groups:
            obj.vertex_groups.remove(g)
        skin_sanitized_reports.append({'object':obj.name,'removed_groups':bad_names,'reassigned_vertices':reassigned})
        print('SKIN_SANITIZED',obj.name,'removed',bad_names,'reassigned',reassigned)
    return skin_sanitized_reports


def collect_hidden_targets(mapped_cids, recon_cids, components, failed_cids, find_official):
    hidden_targets=[]
    for cid in sorted(mapped_cids-recon_cids):
        if components[cid].get('texture_only_passthrough'):
            continue
        if components[cid].get('vanilla_fallback_conditions'):
            continue
        if components[cid].get('cpu_posed'):
            if components[cid].get('pass_through_visible', True):
                print('CPU_POSED_PASSTHROUGH', cid, Path(components[cid]['mesh']).stem, '(kept visible, texture overrides not yet applied)')
                continue
            # Every pass-through draw is blocked by a switch default (e.g. the
            # component only redraws the native mesh inside `if $mask == 1` with
            # `$mask` defaulting to 0), so the source mod hides it as well. EFF
            # cannot gate a native renderer, so hide it unconditionally and let
            # the export report the unrepresentable switch.
            print('CONDITIONAL_PASSTHROUGH_HIDDEN', cid, Path(components[cid]['mesh']).stem,
                  components[cid].get('pass_through_conditions'))
        if cid in failed_cids:
            print('FAILED_RECON_PASSTHROUGH', cid, Path(components[cid]['mesh']).stem, '(kept visible because reconstruction failed)')
            continue
        token=Path(components[cid]['mesh']).stem
        obj=find_official(token)
        obj.hide_render=True
        hidden_targets.append(obj)
    return hidden_targets


def repair_degenerate_triangles(objects):
    """Nudge degenerate triangles so MikkTSpace tangent generation never sees a
    zero UV or zero area triangle (upstream raises `cannot generate a usable
    tangent`). UV nudges are per-loop (1e-4) and position nudges per-vertex
    (1e-5), invisible in-game."""
    import numpy as np
    reports=[]
    for obj in objects:
        mesh=obj.data
        if not mesh.loop_triangles:
            mesh.calc_loop_triangles()
        ntris=len(mesh.loop_triangles)
        if not ntris:
            continue
        tri_loops=np.empty(ntris*3,dtype=np.int32)
        mesh.loop_triangles.foreach_get('loops',tri_loops)
        tri_loops=tri_loops.reshape(-1,3)
        tri_verts=np.empty(ntris*3,dtype=np.int32)
        mesh.loop_triangles.foreach_get('vertices',tri_verts)
        tri_verts=tri_verts.reshape(-1,3)
        pos=np.empty(len(mesh.vertices)*3,dtype=np.float32)
        mesh.vertices.foreach_get('co',pos)
        pos=pos.reshape(-1,3)
        uv_layer=mesh.uv_layers.get('UV0') if hasattr(mesh.uv_layers,'get') else None
        if uv_layer is None and len(mesh.uv_layers):
            uv_layer=mesh.uv_layers[0]
        uv=None; uv_det=None
        if uv_layer is not None:
            uv=np.empty(len(mesh.loops)*2,dtype=np.float32)
            uv_layer.data.foreach_get('uv',uv)
            uv=uv.reshape(-1,2)
            ua=uv[tri_loops[:,0]]; ub=uv[tri_loops[:,1]]; uc=uv[tri_loops[:,2]]
            uv_det=(ub[:,0]-ua[:,0])*(uc[:,1]-ua[:,1])-(ub[:,1]-ua[:,1])*(uc[:,0]-ua[:,0])
        e1=pos[tri_verts[:,1]]-pos[tri_verts[:,0]]
        e2=pos[tri_verts[:,2]]-pos[tri_verts[:,0]]
        cross=np.cross(e1,e2)
        pos_area=np.einsum('ij,ij->i',cross,cross)
        uv_bad=np.zeros(ntris,dtype=bool) if uv_det is None else ((~np.isfinite(uv_det))|(np.abs(uv_det)<1e-8))
        pos_bad=(~np.isfinite(pos_area))|(pos_area<1e-14)
        bad=np.flatnonzero(uv_bad|pos_bad)
        uv_fixed=0; pos_fixed=0; normal_fixed=0
        if len(bad):
            for t in bad:
                if uv is not None and uv_bad[t]:
                    # Non-finite corner UVs stay broken when only neighbours are nudged;
                    # sanitise them first, then spread the triangle open.
                    for li in tri_loops[t]:
                        if not np.isfinite(uv[li]).all():
                            uv[li]=(0.0,0.0)
                    uv[tri_loops[t,1]]+=np.array([1e-4,0.0],dtype=np.float32)
                    uv[tri_loops[t,2]]+=np.array([0.0,1e-4],dtype=np.float32)
                    uv_fixed+=1
                if pos_bad[t]:
                    for vi in tri_verts[t]:
                        if not np.isfinite(pos[vi]).all():
                            pos[vi]=(0.0,0.0,0.0)
                    pos[tri_verts[t,1]]+=np.array([1e-5,0.0,0.0],dtype=np.float32)
                    pos[tri_verts[t,2]]+=np.array([0.0,1e-5,0.0],dtype=np.float32)
                    pos_fixed+=1
            if uv is not None and uv_fixed:
                uv_layer.data.foreach_set('uv',uv.reshape(-1))
            if pos_fixed:
                mesh.vertices.foreach_set('co',pos.reshape(-1))
                mesh.update()
        # Zero / non-finite custom normals leave the corner unrecoverable in
        # upstream tangent generation (`normal_length == 0`). Replace them with
        # the face normal, preserving every other authored split normal.
        if getattr(mesh,'has_custom_normals',False):
            nloops=len(mesh.loops)
            cn=np.empty(nloops*3,dtype=np.float32)
            mesh.corner_normals.foreach_get('vector',cn)
            cn=cn.reshape(-1,3)
            bad_n=(~np.isfinite(cn).all(axis=1))|((cn*cn).sum(axis=1)<1e-12)
            if bad_n.any():
                npolys=len(mesh.polygons)
                pn=np.empty(npolys*3,dtype=np.float32)
                mesh.polygons.foreach_get('normal',pn)
                pn=pn.reshape(-1,3)
                lstart=np.empty(npolys,dtype=np.int32)
                ltot=np.empty(npolys,dtype=np.int32)
                mesh.polygons.foreach_get('loop_start',lstart)
                mesh.polygons.foreach_get('loop_total',ltot)
                loop_poly=np.empty(nloops,dtype=np.int32)
                for pi in range(npolys):
                    loop_poly[lstart[pi]:lstart[pi]+ltot[pi]]=pi
                cn[bad_n]=pn[loop_poly[bad_n]]
                mesh.normals_split_custom_set([tuple(v) for v in cn])
                mesh.update()
                normal_fixed=int(bad_n.sum())
        if not (uv_fixed or pos_fixed or normal_fixed):
            continue
        if (pos_fixed and not normal_fixed
                and mesh.get('eiem_normal_baseline_crc')
                and mesh.attributes.get('SourceNormal') is not None):
            # Position nudging on sliver triangles can perturb Blender's evaluated
            # corner normals; refresh the baseline CRC so authored SourceNormal stays intact.
            record_normal_baseline(mesh)
        reports.append({'object':obj.name,'uv_triangles_repaired':uv_fixed,'position_triangles_repaired':pos_fixed,'normals_repaired':normal_fixed})
        print('DEGENERATE_TRIANGLES_REPAIRED',obj.name,'uv=%d position=%d normals=%d'%(uv_fixed,pos_fixed,normal_fixed))
    return reports
