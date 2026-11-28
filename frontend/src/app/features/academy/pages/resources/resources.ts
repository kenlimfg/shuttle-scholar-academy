import { ChangeDetectionStrategy, Component, signal, WritableSignal } from '@angular/core';
import { ClassTypes } from './class-types';
import { Coaches } from './coaches';
import { Courts } from './courts';
import { Venues } from './venues';

enum ResourceSection {
  ClassTypes = 'classTypes',
  Venues = 'venues',
  Courts = 'courts',
  Coaches = 'coaches',
}

@Component({
  selector: 'app-resources',
  imports: [ClassTypes, Venues, Courts, Coaches],
  templateUrl: './resources.html',
  styleUrl: '../../ui/catalog.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class Resources {
  protected readonly resourceSection: typeof ResourceSection = ResourceSection;
  protected readonly section: WritableSignal<ResourceSection> = signal(ResourceSection.ClassTypes);
}
