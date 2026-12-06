import {
  ChangeDetectionStrategy,
  Component,
  effect,
  input,
  InputSignal,
  signal,
  WritableSignal,
} from '@angular/core';
import { Students } from '../students/students';
import { ClassTypes } from './class-types';
import { Coaches } from './coaches';
import { Courts } from './courts';
import { Venues } from './venues';
import { ParticipationTypes } from './participation-types';

enum ResourceSection {
  Students = 'students',
  ClassTypes = 'classTypes',
  ParticipationTypes = 'participationTypes',
  Venues = 'venues',
  Courts = 'courts',
  Coaches = 'coaches',
}

@Component({
  selector: 'app-resources',
  imports: [Students, ClassTypes, ParticipationTypes, Venues, Courts, Coaches],
  templateUrl: './resources.html',
  styleUrl: '../../ui/catalog.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class Resources {
  readonly openStudents: InputSignal<boolean> = input(false);
  protected readonly resourceSection: typeof ResourceSection = ResourceSection;
  protected readonly section: WritableSignal<ResourceSection> = signal(ResourceSection.ClassTypes);

  constructor() {
    effect((): void => {
      if (this.openStudents()) this.section.set(ResourceSection.Students);
    });
  }
}
