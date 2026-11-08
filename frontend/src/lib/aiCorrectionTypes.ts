import type {HouseModel, Vec2} from './houseModel';

export interface ObjectBinding { walls:string[]; openings:string[]; rooms:string[] }
export interface DrawingFrame {
  documentId:string; floorId:string; metresPerPixel:number; originM:Vec2;
  scaleStatus:string; scaleBasis:string; bindings:Record<string,ObjectBinding>;
}
export interface CorrectionState {
  version:1;
  /** Frozen imported geometry, used to restore originals after undo. */
  baseline:HouseModel|null;
  recovery?:boolean;
  forceAll?:boolean;
  bindings:Record<string,ObjectBinding>;
  /** Pre-edit entities retain independent 3D properties even after deletion/reclassification. */
  snapshots?:Record<string,{walls:HouseModel['walls'];openings:HouseModel['openings'];rooms:HouseModel['rooms']}>;
  activeSheets?:string[];
  frameVersions?:Record<string,string>;
  initialFrames?:Record<string,DrawingFrame>;
  applied:Record<string,string>;
  supports?:Record<string,string>;
  undo:string[][]; redo:string[][]; inactive:string[];
  audit:{action:'edit'|'undo'|'redo'|'apply'|'review'|'alignment'; at:string; reviewer:string; examples:string[]}[];
  rights?:{source:string; license:string; permission:string};
  approval?:{status:'reviewed'; reviewer:string; at:string; revision:string};
}
